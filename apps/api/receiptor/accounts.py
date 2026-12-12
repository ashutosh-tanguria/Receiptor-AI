"""Supabase identity verification and account-owned workspace access."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, Header, HTTPException, Request
from pydantic import Field

from .schema import StrictModel


@dataclass(frozen=True)
class AccountAccess:
    user_id: str
    workspace_id: str | None = None


class ClaimWorkspace(StrictModel):
    workspace_id: str = Field(min_length=36, max_length=36)
    guest_token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


def reject(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def verified_access(request: Request, authorization: Annotated[str | None, Header()] = None):
    if not authorization or authorization.startswith("Bearer ") and len(authorization) == 50:
        return authorization
    scheme, _, value = authorization.partition(" ")
    workspace_id = None
    if scheme == "Receiptor":
        workspace_id, _, value = value.partition(":")
        try:
            workspace_id = str(UUID(workspace_id))
        except ValueError:
            reject(401, "invalid_workspace", "Select an account workspace")
    elif scheme != "Bearer":
        return None
    if not (
        value.count(".") == 2
        and 60 < len(value) < 8192
        and value.isascii()
        and not any(c.isspace() for c in value)
    ):
        reject(401, "invalid_session", "Sign in again to continue")
    settings = request.app.state.service.settings
    if not settings.supabase_auth_publishable_key or not settings.supabase_url:
        reject(503, "accounts_unavailable", "Account access is unavailable on this server")
    try:
        response = request.app.state.account_client.get(
            f"{settings.supabase_url}/auth/v1/user",
            headers={"apikey": settings.supabase_auth_publishable_key, "Authorization": f"Bearer {value}"},
        )
    except httpx.HTTPError:
        reject(503, "identity_unavailable", "The identity service is unavailable. Try again in a moment.")
    if response.status_code in (400, 401, 403):
        reject(401, "invalid_session", "Sign in again to continue")
    if not response.is_success:
        reject(503, "identity_unavailable", "The identity service is unavailable. Try again in a moment.")
    try:
        user = response.json()
        if user.get("is_anonymous") or user.get("role") != "authenticated":
            raise ValueError
        user_id = str(UUID(user["id"]))
    except (AttributeError, KeyError, TypeError, ValueError):
        reject(401, "invalid_session", "Sign in again to continue")
    return AccountAccess(user_id, workspace_id)


Auth = Annotated[str | AccountAccess | None, Depends(verified_access)]


def account(authorization):
    if not isinstance(authorization, AccountAccess):
        reject(401, "account_required", "Sign in to manage account workspaces")
    return authorization.user_id
