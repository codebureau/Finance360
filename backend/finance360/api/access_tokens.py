"""``/api/access-tokens``: create, list and revoke Access tokens (ADR-0027 section 3). Thin: every
rule is in ``capabilities.auth.tokens``.

Only the owner's Session reaches these routes (a token is accepted on ``/mcp`` and nowhere else),
so a token can never create or revoke one. The token itself is in the create response only, once.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from finance360.api.deps import OwnerDep, SessionDep
from finance360.api.household import ERRORS
from finance360.capabilities.auth import tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.core.models.access_token import AccessToken

router = APIRouter(prefix="/api/access-tokens", tags=["access-tokens"])


class AccessTokenOut(BaseModel):
    id: int
    label: str
    prefix: str = Field(description="The start of the token, to tell tokens apart. Not usable.")
    scopes: list[str]
    status: str = Field(description="'active', 'expired' or 'revoked'.")
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None = Field(description="When it last reached /mcp; null if never.")


class AccessTokenCreatedOut(AccessTokenOut):
    token: str = Field(description="The token. Shown this once; only its hash is stored.")


class AccessTokenIn(BaseModel):
    label: str = Field(description="What the token is for, such as the machine using it.")
    days: int | None = Field(
        default=None,
        description=f"Days until it expires: {tokens.DEFAULT_DAYS} by default, at most "
        f"{tokens.MAX_DAYS}.",
    )


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None else None


def _status(row: AccessToken, now: datetime) -> str:
    if row.revoked_at is not None:
        return "revoked"
    return "expired" if row.expires_at <= now else "active"


def _out(row: AccessToken, now: datetime) -> AccessTokenOut:
    return AccessTokenOut(
        id=row.id,
        label=row.label,
        prefix=row.prefix,
        scopes=[str(s) for s in row.scopes],
        status=_status(row, now),
        created_at=row.created_at.replace(tzinfo=UTC),
        expires_at=row.expires_at.replace(tzinfo=UTC),
        revoked_at=_utc(row.revoked_at),
        last_used_at=_utc(row.last_used_at),
    )


@router.get(
    "",
    response_model=list[AccessTokenOut],
    operation_id="listAccessTokens",
    responses=ERRORS,  # type: ignore[arg-type]
)
def list_tokens(session: SessionDep, principal: OwnerDep) -> list[AccessTokenOut]:
    now = utcnow()
    return [_out(row, now) for row in tokens.list_tokens(session)]


@router.post(
    "",
    status_code=201,
    response_model=AccessTokenCreatedOut,
    operation_id="createAccessToken",
    responses=ERRORS,  # type: ignore[arg-type]
)
def create_token(
    body: AccessTokenIn, session: SessionDep, principal: OwnerDep
) -> AccessTokenCreatedOut:
    now = utcnow()
    row, token = tokens.create(session, principal.login_id, body.label, body.days, now=now)
    return AccessTokenCreatedOut(**_out(row, now).model_dump(), token=token)


@router.post(
    "/{token_id}/revoke",
    response_model=AccessTokenOut,
    operation_id="revokeAccessToken",
    responses=ERRORS,  # type: ignore[arg-type]
)
def revoke_token(token_id: int, session: SessionDep, principal: OwnerDep) -> AccessTokenOut:
    now = utcnow()
    return _out(tokens.revoke(session, token_id, principal.login_id, now=now), now)
