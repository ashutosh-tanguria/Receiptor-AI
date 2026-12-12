"""Expiring one-use invitations bind an account to an existing participant."""

import time

from pydantic import Field
from sqlalchemy import select, update

from .accounts import Auth, account
from .db import ExpenseGroup, GroupInvite, GroupMember, Workspace, digest, new_token
from .schema import StrictModel


class InviteParticipant(StrictModel):
    participant_id: str = Field(min_length=36, max_length=36)


class AcceptInvitation(StrictModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class RenameGroup(StrictModel):
    name: str = Field(min_length=1, max_length=60)


def register_collaboration(api, db, prefix, owner, scoped, error):
    def manage(session, auth, workspace_id, group_id, *, write=False):
        account(auth)
        workspace = owner(session, auth, workspace_id, write=write)
        group = scoped(session, ExpenseGroup, group_id, workspace)
        if write:
            session.refresh(group, with_for_update=True)
        return group

    @api.get(prefix + "/{group_id}/members")
    def members(workspace_id: str, group_id: str, authorization: Auth = None):
        with db.session() as session:
            group = manage(session, authorization, workspace_id, group_id)
            invitations = session.scalars(
                select(GroupInvite).where(
                    GroupInvite.group_id == group.id,
                    GroupInvite.expires > int(time.time()),
                    ~GroupInvite.revoked,
                    GroupInvite.consumed_by.is_(None),
                )
            )
            linked = set(
                session.scalars(select(GroupMember.participant_id).where(GroupMember.group_id == group.id))
            )
            return {
                "linked": sorted(linked),
                "invitations": [
                    {"id": invite.id, "participant_id": invite.participant_id, "expires": invite.expires}
                    for invite in invitations
                ],
            }

    @api.patch(prefix + "/{group_id}")
    def rename(workspace_id: str, group_id: str, body: RenameGroup, authorization: Auth = None):
        with db.session(write=True) as session:
            group = manage(session, authorization, workspace_id, group_id, write=True)
            group.name = body.name
            return {"name": group.name}

    @api.post(prefix + "/{group_id}/invitations", status_code=201)
    def invite(workspace_id: str, group_id: str, body: InviteParticipant, authorization: Auth = None):
        with db.session(write=True) as session:
            group = manage(session, authorization, workspace_id, group_id, write=True)
            pid = body.participant_id
            if pid not in {person["id"] for person in group.participants}:
                error(404, "not_found", "Participant was not found")
            if session.scalar(
                select(GroupMember).where(GroupMember.group_id == group.id, GroupMember.participant_id == pid)
            ):
                error(409, "member_exists", "This participant already has an account")
            session.execute(
                update(GroupInvite)
                .where(
                    GroupInvite.group_id == group.id,
                    GroupInvite.participant_id == pid,
                    GroupInvite.consumed_by.is_(None),
                )
                .values(revoked=True)
            )
            token, token_hash = new_token()
            invitation = GroupInvite(
                group_id=group.id,
                participant_id=pid,
                token_hash=token_hash,
                expires=int(time.time()) + 24 * 3600,
            )
            session.add(invitation)
            session.flush()
            return {"id": invitation.id, "token": token, "expires": invitation.expires}

    @api.delete(prefix + "/{group_id}/invitations/{invite_id}")
    def revoke(workspace_id: str, group_id: str, invite_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            group = manage(session, authorization, workspace_id, group_id, write=True)
            invitation = session.get(GroupInvite, invite_id)
            if not invitation or invitation.group_id != group.id:
                error(404, "not_found", "Invitation was not found")
            invitation.revoked = True
            return {"revoked": True}

    @api.delete(prefix + "/{group_id}/members/{participant_id}")
    def remove(workspace_id: str, group_id: str, participant_id: str, authorization: Auth = None):
        with db.session(write=True) as session:
            group = manage(session, authorization, workspace_id, group_id, write=True)
            member = session.scalar(
                select(GroupMember).where(
                    GroupMember.group_id == group.id, GroupMember.participant_id == participant_id
                )
            )
            if member:
                session.delete(member)
            return {"removed": True}

    @api.post("/api/group-invitations/accept")
    def accept(body: AcceptInvitation, authorization: Auth = None):
        user_id = account(authorization)
        with db.session(write=True) as session:
            invitation = session.scalar(
                select(GroupInvite).where(GroupInvite.token_hash == digest(body.token))
            )
            if not invitation:
                error(404, "not_found", "Invitation is unavailable")
            group = session.scalar(
                select(ExpenseGroup)
                .join(Workspace)
                .where(ExpenseGroup.id == invitation.group_id, ~Workspace.deleting)
                .with_for_update(of=ExpenseGroup)
            )
            if not group:
                error(404, "not_found", "Invitation is unavailable")
            session.refresh(invitation)
            if invitation.revoked or invitation.expires <= int(time.time()):
                error(404, "not_found", "Invitation expired or was revoked")
            prior = session.get(GroupMember, (group.id, user_id))
            if invitation.consumed_by:
                if (
                    invitation.consumed_by == user_id
                    and prior
                    and prior.participant_id == invitation.participant_id
                ):
                    return {"id": group.id}
                error(404, "not_found", "Invitation was already used")
            if prior or session.scalar(
                select(GroupMember).where(
                    GroupMember.group_id == group.id, GroupMember.participant_id == invitation.participant_id
                )
            ):
                error(409, "member_exists", "This account or participant is already linked")
            session.add(
                GroupMember(group_id=group.id, user_id=user_id, participant_id=invitation.participant_id)
            )
            invitation.consumed_by = user_id
            return {"id": group.id}

    @api.delete("/api/group-memberships/{group_id}")
    def leave(group_id: str, authorization: Auth = None):
        user_id = account(authorization)
        with db.session(write=True) as session:
            session.scalar(select(ExpenseGroup).where(ExpenseGroup.id == group_id).with_for_update())
            member = session.get(GroupMember, (group_id, user_id))
            if member:
                session.delete(member)
            return {"removed": True}
