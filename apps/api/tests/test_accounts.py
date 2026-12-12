from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from receiptor.config import Settings
from receiptor.db import Workspace
from receiptor.main import create_app


def test_verified_accounts_claim_guest_in_place_and_isolate(tmp_path, monkeypatch):
    app = create_app(
        Settings(
            _env_file=None,
            database_url=f"sqlite:///{tmp_path / 'accounts.sqlite'}",
            supabase_url="https://identity.example",
            supabase_auth_publishable_key="sb_publishable_fixture",
        ),
        start_worker=False,
    )
    first, second = "header." + "x" * 60 + ".signature", "header." + "y" * 60 + ".signature"
    ids = {first: str(uuid4()), second: str(uuid4())}

    def identity(url, *, headers):
        assert url == "https://identity.example/auth/v1/user"
        token = headers["Authorization"].removeprefix("Bearer ")
        if token not in ids:
            return httpx.Response(401)
        return httpx.Response(200, json={"id": ids[token], "role": "authenticated", "is_anonymous": False})

    with TestClient(app) as client:
        monkeypatch.setattr(app.state.account_client, "get", identity)
        guest = client.post("/api/workspaces", json={"name": "Existing tab"}).json()
        path = f"/api/workspaces/{guest['id']}"
        guest_auth = {"Authorization": f"Bearer {guest['token']}"}
        original = client.post(
            path + "/expenses/manual",
            headers=guest_auth,
            json={
                "merchant": "Synthetic office",
                "date": "2026-12-03",
                "currency": "INR",
                "total": "42.00",
                "request_key": str(uuid4()),
            },
        )
        assert original.status_code == 201, original.text
        receipt = original.json()["receipt_id"]
        account = {"Authorization": f"Bearer {first}"}
        other = {"Authorization": f"Receiptor {guest['id']}:{second}"}
        session = {"Authorization": f"Receiptor {guest['id']}:{first}"}
        claim = "/api/accounts/workspaces/claim"
        proof = {"workspace_id": guest["id"], "guest_token": guest["token"]}
        assert client.post(claim, json=proof).status_code == 401
        assert client.post(claim, headers=account, json={**proof, "guest_token": "a" * 43}).status_code == 404
        assert client.get(path, headers=other).status_code == 404
        assert client.post(claim, headers=account, json=proof).json()["id"] == guest["id"]
        assert client.post(claim, headers=account, json=proof).json()["id"] == guest["id"]
        assert client.post(claim, headers=other, json=proof).status_code == 404
        assert client.get(path, headers=guest_auth).status_code == 401
        assert client.get("/api/accounts/workspaces", headers=account).json()[0]["id"] == guest["id"]
        assert client.get("/api/accounts/workspaces", headers=other).json() == []
        assert client.get(path + "/analytics", headers=session).json()["totals"]["verified"] == "42.00"
        assert client.get(f"/api/receipts/{receipt}/original", headers=other).status_code == 404
        assert client.get(f"/api/receipts/{receipt}/original", headers=session).status_code == 200
        invalid = {"Authorization": f"Receiptor {guest['id']}:{first[:-1]}"}
        assert client.get(path, headers=invalid).status_code == 401
        service = app.state.service
        with service.db.session(write=True) as database:
            database.get(Workspace, guest["id"]).created = "2020-01-01T00:00:00"
        service.cleanup()
        assert client.get(path, headers=session).status_code == 200

        other_guest = client.post("/api/workspaces", json={"name": "Member workspace"}).json()
        other_path = f"/api/workspaces/{other_guest['id']}"
        other_account = {"Authorization": f"Bearer {second}"}
        other_session = {"Authorization": f"Receiptor {other_guest['id']}:{second}"}
        assert (
            client.post(
                claim,
                headers=other_account,
                json={"workspace_id": other_guest["id"], "guest_token": other_guest["token"]},
            ).status_code
            == 200
        )
        group_item = client.post(
            f"{path}/groups",
            headers=session,
            json={"name": "Field trip", "currency": "INR", "participants": ["Owner", "Member"]},
        ).json()
        group_id = group_item["id"]
        home = f"{path}/groups/{group_id}"
        away = f"{other_path}/groups/{group_id}"
        owner_id, member_id = (
            person["id"] for person in client.get(home, headers=session).json()["participants"]
        )
        assert client.get(away, headers=other_session).status_code == 404
        create_invite = home + "/invitations"

        def invite():
            response = client.post(create_invite, headers=session, json={"participant_id": member_id})
            assert response.status_code == 201, response.text
            return response.json()

        old = invite()
        assert client.delete(f"{create_invite}/{old['id']}", headers=session).status_code == 200
        join = "/api/group-invitations/accept"
        assert client.post(join, headers=other_account, json={"token": old["token"]}).status_code == 404
        expiring = invite()
        from receiptor.db import GroupInvite

        with service.db.session(write=True) as database:
            database.get(GroupInvite, expiring["id"]).expires = 1
        assert client.post(join, headers=other_account, json={"token": expiring["token"]}).status_code == 404
        invitation = invite()
        assert (
            client.post(join, headers=other_account, json={"token": invitation["token"]}).json()["id"]
            == group_id
        )
        assert client.post(join, headers=account, json={"token": invitation["token"]}).status_code == 404
        group = client.get(away, headers=other_session).json()
        assert group["participant_id"] == member_id and group["eligible_receipts"] == []
        assert client.patch(away, headers=other_session, json={"name": "Unauthorized"}).status_code == 404
        assert client.get(f"/api/receipts/{receipt}/original", headers=other_session).status_code == 404
        member_receipt = client.post(
            other_path + "/expenses/manual",
            headers=other_session,
            json={
                "merchant": "Shared meal",
                "date": "2026-12-03",
                "currency": "INR",
                "total": "101.01",
                "request_key": str(uuid4()),
            },
        ).json()["receipt_id"]
        split = {
            "receipt_id": member_receipt,
            "amount": "101.01",
            "method": "equal",
            "revision": 0,
            "request_key": str(uuid4()),
            "shares": {owner_id: "", member_id: ""},
            "paid": {owner_id: "1.01", member_id: "100.00"},
        }
        assert client.post(away + "/allocations", headers=other_session, json=split).status_code == 200
        group = client.get(home, headers=session).json()
        assert not group["stale"] and group["allocated_total"] == "101.01"
        assert group["allocations"][0]["own_receipt"] is False
        assert client.get(f"/api/receipts/{member_receipt}/original", headers=session).status_code == 404
        contribution = {
            "kind": "contribution",
            "amount": "20.00",
            "sender": member_id,
            "date": "2026-12-04",
            "status": "confirmed",
            "revision": 1,
            "request_key": str(uuid4()),
        }
        assert client.post(away + "/transfers", headers=other_session, json=contribution).status_code == 403
        response = client.post(
            away + "/transfers", headers=other_session, json={**contribution, "status": "pending"}
        )
        assert response.status_code == 200, response.text
        transfer = client.get(home, headers=session).json()["transfers"][0]
        decision = {"action": "confirm", "revision": 2, "request_key": str(uuid4())}
        assert (
            client.post(
                f"{away}/transfers/{transfer['id']}/decision", headers=other_session, json=decision
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"{home}/transfers/{transfer['id']}/decision", headers=session, json=decision
            ).status_code
            == 200
        )
        assert client.get(home, headers=session).json()["fund"]["remaining"] == "20.00"
        assert client.get(path + "/analytics", headers=session).json()["totals"]["verified"] == "42.00"
        assert client.delete(f"/api/group-memberships/{group_id}", headers=other_account).status_code == 200
        assert client.get(away, headers=other_session).status_code == 404
