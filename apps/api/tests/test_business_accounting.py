import csv
import io
from decimal import Decimal
from uuid import uuid4
from xml.etree import ElementTree

import httpx
from fastapi.testclient import TestClient

from receiptor.config import Settings
from receiptor.main import create_app


def test_business_policy_roles_and_reimbursement(tmp_path, monkeypatch):
    app = create_app(
        Settings(
            _env_file=None,
            database_url=f"sqlite:///{tmp_path / 'business.sqlite'}",
            supabase_url="https://identity.example",
            supabase_auth_publishable_key="fixture",
        ),
        start_worker=False,
    )
    principals = {
        name: (str(uuid4()), "header." + name * 20 + ".signature")
        for name in ("admin", "employee", "manager", "finance", "other")
    }
    users = {token: user for user, token in principals.values()}

    def identity(url, *, headers):
        user = users.get(headers["Authorization"].removeprefix("Bearer "))
        return (
            httpx.Response(200, json={"role": "authenticated", "id": user}) if user else httpx.Response(401)
        )

    with TestClient(app) as client:
        monkeypatch.setattr(app.state.account_client, "get", identity)

        def workspace(role):
            user, token = principals[role]
            data = client.post(
                "/api/workspaces", headers={"Authorization": f"Bearer {token}"}, json={"name": role}
            ).json()
            return user, "/api/workspaces/" + data["id"], {"Authorization": f"Receiptor {data['id']}:{token}"}

        _, admin_path, admin = workspace("admin")
        emp_id, emp_path, employee = workspace("employee")
        mgr_id, mgr_path, manager = workspace("manager")
        fin_id, fin_path, finance = workspace("finance")
        _, outside_path, outside = workspace("other")
        company = client.post(
            admin_path + "/businesses", headers=admin, json={"name": "Alder Business"}
        ).json()["id"]

        def base(path):
            return f"{path}/businesses/{company}"

        for role, user in (("employee", emp_id), ("manager", mgr_id), ("finance", fin_id)):
            assert (
                client.post(
                    base(admin_path) + "/members", headers=admin, json={"role": role, "user_id": user}
                ).status_code
                == 200
            )
        assert client.get(emp_path + "/businesses", headers=employee).json()[0]["role"] == "employee"
        assert client.get(base(outside_path) + "/claims", headers=outside).status_code == 404
        assert (
            client.post(
                base(emp_path) + "/members", headers=employee, json={"user_id": emp_id, "role": "finance"}
            ).status_code
            == 403
        )
        assert (
            client.patch(
                base(admin_path) + "/policy",
                headers=admin,
                json={
                    "category_limits": {"travel": "100.00"},
                    "receipt_required": False,
                    "finance_threshold": "125.00",
                },
            ).status_code
            == 200
        )

        def expense(path, auth, amount, merchant):
            response = client.post(
                path + "/expenses/manual",
                headers=auth,
                json={
                    "merchant": merchant,
                    "date": "2026-12-07",
                    "currency": "INR",
                    "total": amount,
                    "category": "travel",
                    "request_key": str(uuid4()),
                },
            )
            assert response.status_code == 201, response.text
            return response.json()["receipt_id"]

        def make_claim(path, auth, source):
            response = client.post(
                base(path) + "/claims",
                headers=auth,
                json={"receipt_id": source, "purpose": "Airport transfer"},
            )
            assert response.status_code == 201, response.text
            return response.json()["id"]

        def decision(path, auth, claim, action, revision, comment=""):
            return client.post(
                base(path) + f"/claims/{claim}/decision",
                headers=auth,
                json={
                    "action": action,
                    "revision": revision,
                    "comment": comment,
                },
            )

        expense_id = expense(emp_path, employee, "140.00", "Expense taxi")
        claim = make_claim(emp_path, employee, expense_id)
        assert client.get(base(mgr_path) + "/claims", headers=manager).json() == []
        assert decision(emp_path, employee, claim, "submit", 0).json()["state"] == "manager_review"
        assert decision(emp_path, employee, claim, "approve", 1).status_code == 403
        assert decision(fin_path, finance, claim, "approve", 1).status_code == 409
        assert decision(mgr_path, manager, claim, "approve", 1).status_code == 422
        assert client.get(f"/api/receipts/{expense_id}/original", headers=manager).status_code == 404
        assert client.get(base(mgr_path) + f"/claims/{claim}/evidence", headers=manager).status_code == 200
        assert (
            decision(mgr_path, manager, claim, "approve", 1, "Approved exception").json()["state"]
            == "finance_review"
        )
        assert (
            decision(fin_path, finance, claim, "approve", 2, "Exception recorded").json()["state"]
            == "approved"
        )
        assert (
            decision(fin_path, finance, claim, "reimburse", 3, "Payment recorded").json()["state"]
            == "reimbursed"
        )
        assert decision(fin_path, finance, claim, "reimburse", 4, "Repeat").status_code == 409
        group = client.get(base(emp_path) + "/claims", headers=employee).json()
        assert group[0]["financial"]["policy_issues"] == ["Amount exceeds the category limit."]
        assert [event["action"] for event in group[0]["history"]] == [
            "submit",
            "approve",
            "approve",
            "reimburse",
        ]
        assert client.get(emp_path + "/analytics", headers=employee).json()["totals"]["verified"] == "140.00"
        low = make_claim(emp_path, employee, expense(emp_path, employee, "75.00", "Small ride"))
        assert decision(emp_path, employee, low, "submit", 0).status_code == 200
        assert (
            decision(mgr_path, manager, low, "reject", 1, "Missing business context").json()["state"]
            == "rejected"
        )
        assert decision(emp_path, employee, low, "submit", 2).status_code == 200
        assert decision(mgr_path, manager, low, "approve", 3).json()["state"] == "approved"

        self_claim = make_claim(mgr_path, manager, expense(mgr_path, manager, "80.00", "Manager ride"))
        assert decision(mgr_path, manager, self_claim, "submit", 0).status_code == 200
        assert decision(mgr_path, manager, self_claim, "approve", 1).status_code == 403


def test_accounting_uses_verified_contributions_and_preserves_unknown_tax(tmp_path):
    app = create_app(
        Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'export.sqlite'}"), start_worker=False
    )
    with TestClient(app) as client:
        space = client.post("/api/workspaces", json={"name": "Export check"}).json()
        path = "/api/workspaces/" + space["id"]
        token = {"Authorization": f"Bearer {space['token']}"}
        endpoint = path + "/accounting-export"
        fields = {
            "merchant": "Alder & Birch",
            "date": "2026-12-07",
            "currency": "INR",
            "category": "office",
            "total": "50.00",
            "request_key": str(uuid4()),
        }
        assert client.post(path + "/expenses/manual", headers=token, json=fields).status_code == 201
        assert (
            client.post(
                path + "/expenses/manual", headers=token, json={**fields, "request_key": str(uuid4())}
            ).status_code
            == 201
        )
        assert client.post(endpoint, json={}).status_code == 401
        preview = client.post(endpoint, headers=token, json={}).json()
        assert preview["count"] == 1 and preview["total"] == "50.00"
        assert preview["sample"][0]["converted_tax"] is None
        assert client.post(endpoint, headers=token, json={"preview": False}).status_code == 409
        opts = {"preview": False, "fingerprint": preview["fingerprint"]}
        generic = client.post(endpoint, headers=token, json=opts)
        assert generic.headers["X-Receipt-Fingerprint"] == preview["fingerprint"]
        row = next(csv.DictReader(io.StringIO(generic.text)))
        assert row["Known tax in reporting currency"] == "" and row["Tax evidence"] == "unknown"
        qb = client.post(endpoint, headers=token, json={**opts, "format": "quickbooks"})
        assert list(csv.reader(io.StringIO(qb.text)))[1] == ["07/12/2026", "Alder & Birch", "-50.00"]
        assert client.post(endpoint, headers=token, json={**opts, "format": "zoho"}).status_code == 422
        mapping = {"offset_ledger": "Reimbursement payable", "category_ledgers": {"office": "Office & admin"}}
        zoho = client.post(endpoint, headers=token, json={**opts, **mapping, "format": "zoho"})
        assert next(csv.DictReader(io.StringIO(zoho.text)))["Expense Account"] == "Office & admin"
        tally = client.post(endpoint, headers=token, json={**opts, **mapping, "format": "tally"})
        xml = ElementTree.fromstring(tally.content)
        assert sum(Decimal(node.text) for node in xml.findall(".//AMOUNT")) == 0
        assert xml.findtext(".//NARRATION").startswith("Alder & Birch")
        assert client.post(endpoint, headers=token, json={"currency": "USD"}).json()["count"] == 0
        assert client.post(endpoint, headers=token, json={"start": "2026-12-08"}).json()["count"] == 0
