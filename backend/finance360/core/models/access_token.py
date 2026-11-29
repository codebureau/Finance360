"""Access tokens (ADR-0027 section 3): a scoped, expiring, revocable bearer token for ``/mcp``.

Only the SHA-256 of the token is stored (it has 256 random bits, so no slow hash is needed), with
a short display prefix so the owner can tell tokens apart. The token itself is shown once, when it
is created.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from finance360.core.db import Base

#: The one scope there is (ADR-0027 section 3): the profile-authoring tools of ``/mcp``.
SCOPE_PROFILES = "mcp:profiles"
SCOPES = (SCOPE_PROFILES,)


class AccessToken(Base):
    __tablename__ = "access_token"
    __table_args__ = (
        CheckConstraint("length(trim(label)) > 0", name="label_not_blank"),
        CheckConstraint("length(token_hash) = 64", name="token_hash_sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    #: Hex SHA-256 of the token. Unique, and the lookup key: the token is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    #: The first characters of the token, shown so tokens can be told apart. Never enough to use.
    prefix: Mapped[str] = mapped_column(String(16))
    #: The scopes the token carries (a list of strings; ``SCOPES`` holds the known ones).
    scopes: Mapped[list[Any]] = mapped_column(JSON)
    login_id: Mapped[int] = mapped_column(ForeignKey("login.id"))
    #: UTC, stored naive like every timestamp here.
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    #: When it last authenticated a request to ``/mcp`` (touched at most once a minute).
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
