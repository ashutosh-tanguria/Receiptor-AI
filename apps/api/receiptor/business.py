"""Account-scoped policy checks, expense claims, and recorded reimbursement decisions."""

from collections import Counter
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import Response
from pydantic import Field
from sqlalchemy import select

from .accounts import Auth, account
from .db import (
    AccountWorkspace,
    Business,
    BusinessClaim,
    BusinessEvent,
    BusinessMember,
    Document,
    Receipt,
    SourceBlob,
    Workspace,
)
from .finance import rounded, units
from .ledger import make_snapshot
from .notifications import money_text, outcome
from .schema import Category, StrictModel, number


class BusinessInput(StrictModel):
    name: str = Field(min_length=2, max_length=60)


class PolicyInput(StrictModel):
    category_limits: dict[Category, str] = Field(default_factory=dict, max_length=7)
    restricted: set[Category] | list[Category] = Field(default_factory=list)
    receipt_required: bool = True
    finance_threshold: str | None = Field(None, max_length=24)


class MemberInput(StrictModel):
    user_id: str = Field(min_length=36, max_length=36)
    role: Literal["employee", "manager", "finance"]


class ClaimInput(StrictModel):
    receipt_id: str = Field(min_length=36, max_length=36)
    purpose: str = Field(min_length=3, max_length=400)


class Decision(StrictModel):
    revision: int = Field(ge=0)
    action: Literal["submit", "approve", "reject", "reimburse"]
    comment: str = Field("", max_length=400)


def policy_issues(policy, row):
    category = row["category"]
    limit = number(policy.get("category_limits", {}).get(category))
    amount = number(row["total"])
    return [
        problem
        for applies, problem in (
            (category in policy.get("restricted", []), "Category is restricted."),
            (limit is not None and amount > limit, "Amount exceeds the category limit."),
            (
                policy.get("receipt_required", True) and row["source_type"] == "manual",
                "Supporting receipt required.",
            ),
        )
        if applies
    ]


def claim_answer(session, user_id):
    managed = (
        select(Business.id)
        .join(AccountWorkspace, AccountWorkspace.workspace_id == Business.workspace_id)
        .where(AccountWorkspace.user_id == user_id)
    )
    reviewing = select(BusinessMember.business_id).where(
        BusinessMember.user_id == user_id, BusinessMember.role.in_(("manager", "finance"))
    )
    claims = session.scalars(
        select(BusinessClaim.state)
        .join(Business)
        .join(
            Workspace,
            Workspace.id == Business.workspace_id,
        )
        .where(
            ~Workspace.deleting,
            (BusinessClaim.claimant == user_id)
            | (BusinessClaim.state != "draft") & (Business.id.in_(managed) | Business.id.in_(reviewing)),
        )
    )
    counts = Counter(claims)
    if not counts:
        return "There are no business claims in your account scope.", {}
    waiting = counts["manager_review"] + counts["finance_review"]
    return (
        (
            f"{waiting} claims await review. {counts['approved']} are approved, "
            f"{counts['rejected']} rejected and {counts['reimbursed']} reimbursed."
        ),
        dict(counts),
    )


def register_business(api, service, owner, scoped, error):
    db = service.db
    prefix = "/api/workspaces/{workspace_id}/businesses"

    def role_for(session, business, user):
        if (link := session.get(AccountWorkspace, business.workspace_id)) and link.user_id == user:
            return "admin"
        member = session.get(BusinessMember, (business.id, user))
        return member.role if member else None

    def scope(session, path, identifier, auth, *, write=False):
        user = account(auth)
        personal = owner(session, auth, path, write=write)
        business = session.scalar(
            select(Business)
            .join(Workspace)
            .where(Business.id == identifier, ~Workspace.deleting)
            .with_for_update(read=not write, of=Business)
        )
        role = role_for(session, business, user) if business else None
        if not role:
            error(404, "not_found", "Business was not found")
        return personal, business, user, role

    def summary(business, role):
        return {
            "id": business.id,
            "name": business.name,
            "currency": business.currency,
            "role": role,
            "policy": business.policy,
        }

    @api.get(prefix)
    def businesses(workspace_id: str, authorization: Auth = None):
        user = account(authorization)
        with db.session() as session:
            owner(session, authorization, workspace_id)
            records = session.scalars(
                select(Business)
                .join(Workspace)
                .join(AccountWorkspace)
                .outerjoin(
                    BusinessMember,
                    (BusinessMember.business_id == Business.id) & (BusinessMember.user_id == user),
                )
                .where(
                    ~Workspace.deleting
                    & ((AccountWorkspace.user_id == user) | (BusinessMember.user_id == user))
                )
            )
            return [summary(record, role_for(session, record, user)) for record in records]

    @api.post(prefix, status_code=201)
    def create(workspace_id: str, body: BusinessInput, authorization: Auth = None):
        with db.session(write=True) as session:
            user = account(authorization)
            workspace = owner(session, authorization, workspace_id, write=True)
            if not session.get(AccountWorkspace, workspace.id):
                error(403, "account_workspace", "Save your workspace to your account")
            prior = session.scalar(select(Business).where(Business.workspace_id == workspace.id))
            if prior:
                return summary(prior, role_for(session, prior, user))
            business = Business(workspace_id=workspace.id, name=body.name, currency=workspace.currency)
            session.add(business)
            session.flush()
            return summary(business, "admin")

    @api.patch(prefix + "/{business_id}/policy")
    def set_policy(workspace_id: str, business_id: str, body: PolicyInput, authorization: Auth = None):
        with db.session(write=True) as session:
            _, business, _, role = scope(session, workspace_id, business_id, authorization, write=True)
            if role != "admin":
                error(403, "business_permission", "Only the business administrator can manage policy")
            for raw in [
                *body.category_limits.values(),
                *([body.finance_threshold] if body.finance_threshold is not None else []),
            ]:
                amount = number(raw)
                if amount is None or amount < 0 or amount % units(business.currency):
                    error(
                        422, "invalid_policy_amount", "Use a positive amount with valid currency precision."
                    )
            fields = body.model_dump(mode="json")
            fields["restricted"] = sorted(set(body.restricted))
            business.policy = fields
            return summary(business, role)

    @api.get(prefix + "/{business_id}/members")
    def colleagues(workspace_id: str, business_id: str, authorization: Auth = None):
        with db.session() as session:
            _, business, _, role = scope(session, workspace_id, business_id, authorization)
            if role != "admin":
                error(403, "business_permission", "Only the administrator can manage roles")
            return [
                {"user_id": item.user_id, "role": item.role}
                for item in session.scalars(
                    select(BusinessMember).where(BusinessMember.business_id == business.id)
                )
            ]

    @api.post(prefix + "/{business_id}/members")
    def member(workspace_id: str, business_id: str, body: MemberInput, authorization: Auth = None):
        with db.session(write=True) as session:
            _, business, user, role = scope(session, workspace_id, business_id, authorization, write=True)
            if role != "admin":
                error(403, "business_permission", "Only the business administrator can manage roles")
            try:
                target = str(UUID(body.user_id))
            except ValueError:
                error(422, "invalid_account", "Enter the colleague’s Receiptor account ID")
            if target == user or not session.scalar(
                select(AccountWorkspace.workspace_id).where(AccountWorkspace.user_id == target).limit(1)
            ):
                error(404, "not_found", "Colleague must have a saved Receiptor workspace")
            existing = session.get(BusinessMember, (business.id, target))
            if existing:
                existing.role = body.role
            else:
                session.add(BusinessMember(business_id=business.id, user_id=target, role=body.role))
            return {"user_id": target, "role": body.role}

    @api.get(prefix + "/{business_id}/claims")
    def claims(workspace_id: str, business_id: str, authorization: Auth = None):
        with db.session() as session:
            personal, business, user, role = scope(session, workspace_id, business_id, authorization)
            query = select(BusinessClaim).where(BusinessClaim.business_id == business.id)
            if role == "employee":
                query = query.where(BusinessClaim.claimant == user)
            else:
                query = query.where((BusinessClaim.claimant == user) | (BusinessClaim.state != "draft"))
            items = []
            for claim in session.scalars(query.order_by(BusinessClaim.created.desc()).limit(200)):
                history = session.scalars(
                    select(BusinessEvent)
                    .where(BusinessEvent.claim_id == claim.id)
                    .order_by(BusinessEvent.revision)
                )
                items.append(
                    {
                        "id": claim.id,
                        "receipt_id": claim.receipt_id if claim.workspace_id == personal.id else None,
                        "mine": claim.claimant == user,
                        "purpose": claim.purpose,
                        "state": claim.state,
                        "revision": claim.revision,
                        "financial": {key: value for key, value in claim.data.items() if key != "source_key"},
                        "history": [
                            {
                                "action": event.action,
                                "detail": event.detail,
                                "created": event.created,
                                "actor": event.actor,
                            }
                            for event in history
                        ],
                    }
                )
            return items

    @api.post(prefix + "/{business_id}/claims", status_code=201)
    def draft(workspace_id: str, business_id: str, body: ClaimInput, authorization: Auth = None):
        with db.session(write=True) as session:
            personal, business, user, _ = scope(session, workspace_id, business_id, authorization, write=True)
            receipt = scoped(session, Receipt, body.receipt_id, personal)
            existing = session.scalar(
                select(BusinessClaim).where(
                    BusinessClaim.business_id == business.id, BusinessClaim.receipt_id == receipt.id
                )
            )
            if existing:
                if existing.claimant != user or existing.state not in ("draft", "rejected"):
                    error(409, "claim_exists", "A claim already exists for this receipt")
                if existing.purpose != body.purpose:
                    existing.purpose = body.purpose
                    existing.revision += 1
                    session.add(
                        BusinessEvent(
                            claim_id=existing.id,
                            revision=existing.revision,
                            actor=user,
                            action="edit",
                            detail=body.purpose,
                        )
                    )
                return {"id": existing.id, "revision": existing.revision}
            claim = BusinessClaim(
                business_id=business.id,
                workspace_id=personal.id,
                claimant=user,
                receipt_id=receipt.id,
                purpose=body.purpose,
            )
            session.add(claim)
            session.flush()
            return {"id": claim.id, "revision": claim.revision}

    @api.get(prefix + "/{business_id}/claims/{claim_id}/evidence")
    def claim_evidence(workspace_id: str, business_id: str, claim_id: str, authorization: Auth = None):
        with db.session() as session:
            _, business, user, role = scope(session, workspace_id, business_id, authorization)
            claim = session.get(BusinessClaim, claim_id)
            if (
                not claim
                or claim.business_id != business.id
                or (claim.claimant != user and (role == "employee" or claim.state == "draft"))
            ):
                error(404, "not_found", "Claim evidence was not found")
            source = session.get(Workspace, claim.workspace_id)
            if not source or source.deleting:
                error(404, "not_found", "Claim evidence was not found")
            receipt = scoped(session, Receipt, claim.receipt_id, source)
            document = scoped(session, Document, receipt.document_id, source)
            saved = session.get(SourceBlob, document.id)
        if saved is not None:
            contents = saved.data
        elif document.remote:
            try:
                contents = service.storage.get(f"{document.workspace_id}/{document.id}")
            except httpx.HTTPError:
                error(503, "storage_unavailable", "Claim evidence is temporarily unavailable")
        else:
            error(404, "not_found", "Claim evidence was not found")
        return Response(
            contents,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.name, safe='')}"},
        )

    def verified_source(session, claim, business):
        source = session.get(Workspace, claim.workspace_id)
        if not source or source.deleting:
            error(409, "source_review", "The attached receipt is unavailable")
        receipt = session.scalar(
            select(Receipt)
            .where(Receipt.id == claim.receipt_id, Receipt.workspace_id == source.id)
            .with_for_update(read=True)
        )
        row = (
            next(
                (row for row in make_snapshot(session, source)["rows"] if row["id"] == claim.receipt_id), None
            )
            if receipt
            else None
        )
        if (
            not row
            or not row["financial_ready"]
            or row["currency"] != business.currency
            or (number(row["total"]) or 0) <= 0
        ):
            error(409, "source_review", "Attach a verified positive expense in the business currency")
        document = session.get(Document, receipt.document_id)
        return row, document.sha256

    @api.post(prefix + "/{business_id}/claims/{claim_id}/decision")
    def decide(
        workspace_id: str, business_id: str, claim_id: str, body: Decision, authorization: Auth = None
    ):
        with db.session(write=True) as session:
            _, business, user, role = scope(session, workspace_id, business_id, authorization, write=True)
            claim = session.get(BusinessClaim, claim_id)
            if not claim or claim.business_id != business.id or role == "employee" and claim.claimant != user:
                error(404, "not_found", "Claim was not found")
            mine = claim.claimant == user
            if body.action == "submit" and not mine or body.action != "submit" and mine:
                error(403, "business_permission", "Submit your own claim and review other employees’ claims")
            if body.action != "submit" and role not in ("manager", "finance"):
                error(403, "business_permission", "Manager or finance approval is required")
            if body.revision != claim.revision:
                error(409, "revision_conflict", "This claim changed. Refresh before making a decision.")
            previous = claim.state
            if body.action == "submit" and previous in ("draft", "rejected"):
                row, source_key = verified_source(session, claim, business)
                existing = session.scalar(
                    select(BusinessClaim.id)
                    .where(
                        BusinessClaim.business_id == business.id,
                        BusinessClaim.id != claim.id,
                        BusinessClaim.state.in_(
                            ("manager_review", "finance_review", "approved", "reimbursed")
                        ),
                        BusinessClaim.data["source_key"].as_string() == source_key,
                    )
                    .limit(1)
                )
                if existing:
                    error(409, "duplicate_claim", "This receipt has already been submitted for reimbursement")
                threshold = number(business.policy.get("finance_threshold"))
                claim.data = {
                    **{key: row[key] for key in ("merchant", "date", "category", "currency")},
                    "amount": rounded(number(row["total"]), business.currency),
                    "source_key": source_key,
                    "policy_issues": policy_issues(business.policy, row),
                    "finance_required": threshold is not None and number(row["total"]) >= threshold,
                    "verification": "verified",
                    "source_revision": row["revision"],
                }
                claim.state = "manager_review"
            elif body.action in ("approve", "reject") and previous == f"{role}_review":
                if body.action == "reject":
                    if not body.comment:
                        error(422, "comment_required", "Enter the reason for rejection")
                    claim.state = "rejected"
                else:
                    row, _ = verified_source(session, claim, business)
                    if row["revision"] != claim.data["source_revision"]:
                        error(
                            409,
                            "source_review",
                            "The receipt changed. Reject the claim so it can be resubmitted.",
                        )
                    if claim.data["policy_issues"] and not body.comment:
                        error(422, "comment_required", "Explain the policy exception")
                    if role == "finance" and claim.data.get("manager_actor") == user:
                        error(
                            403, "business_permission", "The finance decision requires a different reviewer"
                        )
                    claim.state = (
                        "finance_review"
                        if role == "manager" and claim.data["finance_required"]
                        else "approved"
                    )
                    if role == "manager":
                        claim.data = {**claim.data, "manager_actor": user}
            elif body.action == "reimburse" and previous == "approved" and role == "finance":
                if not body.comment:
                    error(422, "comment_required", "Enter a reimbursement reference or note")
                row, _ = verified_source(session, claim, business)
                if row["revision"] != claim.data["source_revision"]:
                    error(
                        409,
                        "source_review",
                        "The approved receipt changed. Review the discrepancy before reimbursement.",
                    )
                claim.state = "reimbursed"
            else:
                error(
                    409, "invalid_claim_transition", "This action is unavailable at the claim’s current stage"
                )
            claim.revision += 1
            session.add(
                BusinessEvent(
                    claim_id=claim.id,
                    revision=claim.revision,
                    actor=user,
                    action=body.action,
                    detail=body.comment,
                )
            )
            if claim.state in ("approved", "rejected", "reimbursed"):
                service.notify(
                    session,
                    claim.workspace_id,
                    f"claim:{claim.id}:{claim.revision}",
                    "financial",
                    outcome(
                        "EXPENSE CLAIM " + claim.state.upper(),
                        f"{business.name}\n{claim.purpose}\n{money_text(business.currency, claim.data.get('amount'))}",
                    ),
                    section="Business",
                )
            result = {"id": claim.id, "revision": claim.revision, "state": claim.state}
        service.wake.set()
        return result
