"""Access tokens (ADR-0027 section 3): a bearer token for ``/mcp``, never for ``/api``.

A token is 256 random bits, ``f360_`` plus url-safe text, **shown once** and stored only as its
SHA-256 (high entropy, so no slow hash), with a display prefix, a label, scopes, an expiry (90 days
by default, one year at most) and ``revoked_at``. Only the owner's Session creates or revokes one
(the API layer enforces that; a token is not accepted there at all).

Expiry and revocation are checked on every call, in ``authenticate``. The audit trail is
``auth_event`` (kinds ``token_created``, ``token_revoked``, ``mcp_call``); its ``detail`` holds ids
and counts, never content and never a token.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from finance360.capabilities.auth.events import record_event
from finance360.capabilities.auth.policy import TOUCH_INTERVAL
from finance360.core.errors import FieldError, NotFoundError, ValidationError
from finance360.core.models.access_token import SCOPE_PROFILES, SCOPES, AccessToken

TOKEN_PREFIX = "f360_"  # noqa: S105 - a format marker, not a secret
DEFAULT_DAYS = 90
MAX_DAYS = 365
LABEL_MAX = 80
#: How much of the token the list shows: the marker and a few characters, never enough to use.
DISPLAY_PREFIX = len(TOKEN_PREFIX) + 4


def generate() -> str:
    """A new token: ``f360_`` plus 256 random bits."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def expires_at(now: datetime, days: int) -> datetime:
    return now + timedelta(days=days)


def has_scope(scopes: list[Any], needed: str) -> bool:
    return needed in scopes


def is_usable(row: AccessToken, now: datetime, scope: str) -> bool:
    """Not revoked, not expired and carrying ``scope``. Checked on every call."""
    return row.revoked_at is None and row.expires_at > now and has_scope(row.scopes, scope)


def create(
    session: Session, login_id: int, label: str, days: int | None, *, now: datetime
) -> tuple[AccessToken, str]:
    """Make a token. Returns the row and the token itself, the only time it exists in the clear.

    Raises ``ValidationError`` for a blank or over-long label, or a lifetime outside 1..365 days."""
    label = label.strip()
    errors: list[FieldError] = []
    if not label:
        errors.append(FieldError("label", "Give the token a label, such as the machine it is for."))
    elif len(label) > LABEL_MAX:
        errors.append(FieldError("label", f"Use at most {LABEL_MAX} characters."))
    lifetime = DEFAULT_DAYS if days is None else days
    if not 1 <= lifetime <= MAX_DAYS:
        errors.append(FieldError("days", f"Choose between 1 and {MAX_DAYS} days."))
    if errors:
        raise ValidationError(errors)
    token = generate()
    row = AccessToken(
        label=label,
        token_hash=hash_token(token),
        prefix=token[:DISPLAY_PREFIX],
        scopes=[SCOPE_PROFILES],
        login_id=login_id,
        created_at=now,
        expires_at=expires_at(now, lifetime),
    )
    session.add(row)
    session.flush()
    record_event(
        session,
        "token_created",
        now=now,
        login_id=login_id,
        detail={"token_id": row.id, "scopes": list(SCOPES), "days": lifetime},
    )
    return row, token


def revoke(session: Session, token_id: int, login_id: int, *, now: datetime) -> AccessToken:
    """Revoke a token at once. Revoking one already revoked changes nothing and records nothing."""
    row = session.get(AccessToken, token_id)
    if row is None:
        raise NotFoundError(f"Access token {token_id} does not exist.")
    if row.revoked_at is None:
        row.revoked_at = now
        session.flush()
        record_event(
            session, "token_revoked", now=now, login_id=login_id, detail={"token_id": row.id}
        )
    return row


def revoke_all(session: Session, login_id: int, *, now: datetime, via: str) -> int:
    """Revoke every token not already revoked, each with its own ``token_revoked`` event (ids and
    ``via`` only). Returns how many. Used by the host-side password reset."""
    rows = session.scalars(
        select(AccessToken).where(AccessToken.revoked_at.is_(None)).order_by(AccessToken.id)
    ).all()
    for row in rows:
        row.revoked_at = now
        record_event(
            session,
            "token_revoked",
            now=now,
            login_id=login_id,
            detail={"token_id": row.id, "via": via},
        )
    session.flush()
    return len(rows)


def list_tokens(session: Session) -> list[AccessToken]:
    """Every token, newest first."""
    return list(session.scalars(select(AccessToken).order_by(AccessToken.id.desc())))


def authenticate(
    session: Session, token: str, now: datetime, scope: str = SCOPE_PROFILES
) -> AccessToken | None:
    """The token's row if ``token`` is a live token with ``scope``, else None.

    The stored and offered hashes are compared in constant time. Expiry and revocation are checked
    here, on every call. ``last_used_at`` is touched at most once a minute."""
    offered = hash_token(token)
    row = session.scalars(select(AccessToken).where(AccessToken.token_hash == offered)).first()
    if row is None or not hmac.compare_digest(row.token_hash, offered):
        return None
    if not is_usable(row, now, scope):
        return None
    if row.last_used_at is None or now - row.last_used_at >= TOUCH_INTERVAL:
        row.last_used_at = now
        session.flush()
    return row


def record_call(
    session: Session,
    token_id: int,
    login_id: int,
    tool: str,
    *,
    now: datetime,
    detail: dict[str, Any],
) -> None:
    """Audit one tool call: the token id, the tool, the outcome and counts. Never content."""
    record_event(
        session,
        "mcp_call",
        now=now,
        login_id=login_id,
        detail={"token_id": token_id, "tool": tool, **detail},
    )
