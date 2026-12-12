"""Workspace-authorized endpoints for group splits and recorded transfers."""

from fastapi import Response
from sqlalchemy import select

from .accounts import AccountAccess, Auth
from .collaboration import register_collaboration
from .db import ExpenseGroup, GroupAllocation, GroupEvent, GroupMember, Receipt, Workspace, uid
from .group_reports import group_csv, group_pdf
from .groups import (
    FUND,
    MAX_EVENTS,
    AllocationInput,
    GroupInput,
    GroupMutation,
    TransferDecision,
    TransferInput,
    allocation_plan,
    display,
    eligible_receipt,
    get_group_data,
    group_receipt_rows,
    group_view,
    groups_overview,
    minor,
    render_numbers,
    suggestions,
    validate_transfer,
)
from .ledger import make_snapshot
from .notifications import outcome


def register_group_routes(api, service, owner, scoped, error):
    db = service.db
    prefix = "/api/workspaces/{workspace_id}/groups"
    register_collaboration(api, db, prefix, owner, scoped, error)

    def scope(session, workspace_id, group_id, auth, *, write=False):
        workspace = owner(session, auth, workspace_id, write=write)
        group = session.scalar(
            select(ExpenseGroup)
            .join(Workspace)
            .where(ExpenseGroup.id == group_id, ~Workspace.deleting)
            .with_for_update(read=not write, of=ExpenseGroup)
        )
        if group and group.workspace_id == workspace.id:
            return workspace, group, None
        if group and isinstance(auth, AccountAccess) and not workspace.demo:
            member = session.get(GroupMember, (group.id, auth.user_id))
            if member:
                return workspace, group, member
        error(404, "not_found", "Group was not found")

    def view(session, workspace, group, member):
        rows, owned = group_receipt_rows(session, workspace, group)
        result = group_view(session, group, rows)
        result["eligible_receipts"] = [
            receipt for receipt in result["eligible_receipts"] if receipt["id"] in owned
        ]
        result["participant_id"] = member.participant_id if member else None
        for allocation in result["allocations"]:
            allocation["own_receipt"] = allocation["receipt_id"] in owned
        return result

    def existing(session, group, body):
        return session.scalar(
            select(GroupEvent).where(
                GroupEvent.group_id == group.id,
                GroupEvent.request_key == str(body.request_key),
            )
        )

    def check_revision(group, body):
        if group.revision != body.revision:
            error(409, "revision_conflict", "This group changed. Refresh it before saving.")
        if group.revision >= MAX_EVENTS:
            error(409, "group_history_limit", "This group has reached its event limit")

    def record_event(session, group, body, kind, data, balances, *, label, amount=None, merchant=None):
        group.revision += 1
        event = GroupEvent(
            group_id=group.id,
            revision=group.revision,
            request_key=str(body.request_key),
            kind=kind,
            data=data,
        )
        session.add(event)
        session.flush()
        _, _, updated, _, _ = get_group_data(session, group)
        description = f"Group: {group.name}"
        if merchant:
            description += f"\nExpense: {merchant}"
        if amount is not None:
            description += f"\nAmount: {group.currency} {display(amount, group.currency)}"
        if kind == "allocation":
            names = {person["id"]: person["name"] for person in group.participants}
            shares = data["after"]["shares"]
            description += "\n\nIndividual shares\n" + "\n".join(
                f"• {names[person]}: {group.currency} {display(value, group.currency)}"
                for person, value in shares.items()
            )
        if kind == "settlement" and data.get("status") == "confirmed":
            label = "Settlement completed"
        if (
            kind == "settlement"
            or label == "Settlement completed"
            or any(balance["net"] != updated[person]["net"] for person, balance in balances.items())
        ):
            outstanding = sum(item["amount"] for item in suggestions(updated))
            description += f"\nRemaining group balance to settle: {group.currency} {display(outstanding, group.currency)}"
        service.notify(
            session,
            group.workspace_id,
            f"group:{group.id}:{group.revision}",
            "shared",
            outcome(label.upper(), description),
            section="Groups",
        )
        return {"revision": group.revision}

    def watch_reimbursements(balances, before, after):
        for person, balance in balances.items():
            if balance["paid"] - before.get(person, 0) + after.get(person, 0) < balance["reimbursed"]:
                raise ValueError(
                    "Reverse the relevant fund reimbursement before reducing this payer’s amount"
                )

    @api.get(prefix)
    def list_groups(workspace_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace = owner(session, authorization, workspace_id)
            owned = groups_overview(session, workspace.id)
            joined = []
            if isinstance(authorization, AccountAccess) and not workspace.demo:
                joined = list(
                    session.scalars(
                        select(ExpenseGroup)
                        .join(GroupMember)
                        .join(Workspace)
                        .where(
                            GroupMember.user_id == authorization.user_id,
                            ExpenseGroup.workspace_id != workspace.id,
                            ~Workspace.deleting,
                        )
                    )
                )
            return [
                {
                    "id": group.id,
                    "name": group.name,
                    "currency": group.currency,
                    "participants": len(group.participants),
                }
                for group in (*owned, *joined)
            ]

    @api.post(prefix, status_code=201)
    def create_group(workspace_id: str, body: GroupInput, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace = owner(session, authorization, workspace_id, write=True)
            if workspace.demo:
                error(403, "demo_read_only", "Open a standard workspace to create a group")
            groups = groups_overview(session, workspace.id)
            if len(groups) >= 30:
                error(409, "group_limit", "This workspace has reached its group limit")
            if any(group.name.casefold() == body.name.casefold() for group in groups):
                error(409, "group_exists", "Use a distinct group name")
            group = ExpenseGroup(
                workspace_id=workspace.id,
                name=body.name,
                currency=body.currency,
                participants=[{"id": uid(), "name": name} for name in body.participants],
            )
            session.add(group)
            session.flush()
            return {"id": group.id, "name": group.name}

    @api.get(prefix + "/{group_id}")
    def get_group(workspace_id: str, group_id: str, authorization: Auth = None):
        with db.session() as session:
            workspace, group, member = scope(session, workspace_id, group_id, authorization)
            return view(session, workspace, group, member)

    @api.post(prefix + "/{group_id}/allocations")
    def allocate(workspace_id: str, group_id: str, body: AllocationInput, authorization: Auth = None):
        with db.session(write=not body.preview) as session:
            workspace, group, member = scope(
                session, workspace_id, group_id, authorization, write=not body.preview
            )
            if not body.preview and (prior := existing(session, group, body)):
                return {"revision": prior.revision, "replayed": True}
            check_revision(group, body)
            snapshot = make_snapshot(session, workspace)
            receipt = next(
                (
                    row
                    for row in snapshot["rows"]
                    if row["id"] == body.receipt_id and eligible_receipt(row, group.currency)
                ),
                None,
            )
            if not receipt:
                error(404, "not_found", "Verified receipt was not found in this workspace and group currency")
            prior_allocation = session.get(GroupAllocation, body.receipt_id)
            if prior_allocation and prior_allocation.group_id != group.id:
                error(409, "already_assigned", "This expense already has a shared allocation")
            try:
                plan = allocation_plan(body, group, receipt)
                if member and member.participant_id not in (plan["paid"] | plan["shares"]):
                    raise ValueError("Include yourself as a payer or participant")
                _, _, balances, fund, _ = get_group_data(session, group)
                previous_spend = prior_allocation.data["paid"].get(FUND, 0) if prior_allocation else 0
                if plan["paid"].get(FUND, 0) > previous_spend + fund["remaining"]:
                    raise ValueError("The group fund does not cover this payment")
                watch_reimbursements(
                    balances, prior_allocation.data["paid"] if prior_allocation else {}, plan["paid"]
                )
            except ValueError as exc:
                error(422, "invalid_allocation", str(exc))
            if body.preview:
                return {
                    **render_numbers(plan, group.currency),
                    "shares": render_numbers(plan["shares"], group.currency),
                    "paid": render_numbers(plan["paid"], group.currency),
                }
            before = prior_allocation.data if prior_allocation else None
            if prior_allocation:
                prior_allocation.data = plan
            else:
                session.add(GroupAllocation(receipt_id=receipt["id"], group_id=group.id, data=plan))
            return record_event(
                session,
                group,
                body,
                "allocation",
                {"before": before, "after": plan},
                balances,
                label="Shared expense allocated",
                amount=plan["amount"],
                merchant=receipt["merchant"],
            )

    @api.delete(prefix + "/{group_id}/allocations/{receipt_id}")
    def remove_allocation(
        workspace_id: str, group_id: str, receipt_id: str, body: GroupMutation, authorization: Auth = None
    ):
        with db.session(write=True) as session:
            workspace, group, member = scope(session, workspace_id, group_id, authorization, write=True)
            if prior := existing(session, group, body):
                return {"revision": prior.revision, "replayed": True}
            check_revision(group, body)
            allocation = session.get(GroupAllocation, receipt_id)
            if not allocation or allocation.group_id != group.id:
                error(404, "not_found", "Allocation was not found in this group")
            if member:
                scoped(session, Receipt, allocation.receipt_id, workspace)
            _, _, balances, _, _ = get_group_data(session, group)
            try:
                watch_reimbursements(balances, allocation.data["paid"], {})
            except ValueError as exc:
                error(422, "invalid_allocation", str(exc))
            session.delete(allocation)
            return record_event(
                session,
                group,
                body,
                "remove_allocation",
                {"before": allocation.data},
                balances,
                label="Shared allocation removed",
                amount=allocation.data["amount"],
                merchant=allocation.data["merchant"],
            )

    @api.post(prefix + "/{group_id}/transfers")
    def transfer(workspace_id: str, group_id: str, body: TransferInput, authorization: Auth = None):
        with db.session(write=True) as session:
            workspace, group, member = scope(session, workspace_id, group_id, authorization, write=True)
            if prior := existing(session, group, body):
                return {"revision": prior.revision, "replayed": True}
            check_revision(group, body)
            if member and (
                body.sender != member.participant_id
                or body.status != "pending"
                or body.kind not in ("settlement", "contribution")
            ):
                error(403, "member_permission", "Members can propose their own contributions or settlements.")
            if body.evidence_id:
                scoped(session, Receipt, body.evidence_id, workspace)
            if (
                body.kind == "settlement"
                and body.status == "confirmed"
                and view(session, workspace, group, member)["stale"]
            ):
                error(409, "allocation_review", "Review changed receipt allocations before settling")
            _, _, balances, fund, _ = get_group_data(session, group)
            try:
                details = body.model_dump(exclude={"revision", "request_key", "kind"})
                details["amount"] = minor(body.amount, group.currency)
                validate_transfer(body.kind, details, balances, fund)
            except ValueError as exc:
                error(422, "invalid_transfer", str(exc))
            label = f"{body.kind.replace('_', ' ').capitalize()} recorded"
            if details["status"] == "pending":
                label += " · pending"
            return record_event(
                session, group, body, body.kind, details, balances, label=label, amount=details["amount"]
            )

    @api.post(prefix + "/{group_id}/transfers/{transfer_id}/decision")
    def transfer_decision(
        workspace_id: str, group_id: str, transfer_id: str, body: TransferDecision, authorization: Auth = None
    ):
        with db.session(write=True) as session:
            workspace, group, member = scope(session, workspace_id, group_id, authorization, write=True)
            if prior := existing(session, group, body):
                return {"revision": prior.revision, "replayed": True}
            check_revision(group, body)
            if member:
                error(403, "member_permission", "Only the group owner can confirm or reverse transfers.")
            _, _, balances, fund, transfers = get_group_data(session, group)
            transfer = next((item for item in transfers if item["id"] == transfer_id), None)
            if not transfer:
                error(404, "not_found", "Transfer was not found in this group")
            if body.action == "confirm":
                if transfer["status"] != "pending":
                    error(409, "transfer_state", "Only a pending transfer can be confirmed")
                if transfer["kind"] == "settlement" and view(session, workspace, group, member)["stale"]:
                    error(409, "allocation_review", "Review changed receipt allocations before settling")
                try:
                    validate_transfer(transfer["kind"], transfer, balances, fund)
                except ValueError as exc:
                    error(422, "invalid_transfer", str(exc))
            elif transfer["status"] == "reversed" or (
                transfer["kind"] == "contribution"
                and transfer["status"] == "confirmed"
                and transfer["amount"] > fund["remaining"]
            ):
                error(
                    409,
                    "transfer_state",
                    "The transfer was reversed or the contributed funds have already been used",
                )
            verb = "confirmed" if body.action == "confirm" else "reversed"
            label = (
                "Settlement completed"
                if transfer["kind"] == "settlement" and body.action == "confirm"
                else f"{transfer['kind'].replace('_', ' ').capitalize()} {verb}"
            )
            return record_event(
                session,
                group,
                body,
                body.action,
                {"target": transfer_id},
                balances,
                label=label,
                amount=transfer["amount"],
            )

    @api.get(prefix + "/{group_id}/export")
    def export_group(workspace_id: str, group_id: str, format: str = "csv", authorization: Auth = None):
        with db.session() as session:
            workspace, group, member = scope(session, workspace_id, group_id, authorization)
            report = view(session, workspace, group, member)
        if format not in ("csv", "pdf"):
            error(422, "unsupported_format", "Select CSV or PDF")
        content = group_pdf(report) if format == "pdf" else group_csv(report)
        return Response(
            content,
            media_type="application/pdf" if format == "pdf" else "text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="receiptor-group.{format}"',
                "X-Receipt-Fingerprint": report["fingerprint"],
            },
        )
