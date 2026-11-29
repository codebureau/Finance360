"""Access tokens (ADR-0027 section 3): the ``access_token`` table, and three auth-event kinds.

``access_token`` is a new table: nothing existing is touched. ``auth_event.kind`` gains
``token_created``, ``token_revoked`` and ``mcp_call``. ``kind_known`` is a CHECK constraint, and
SQLite cannot widen a CHECK in place, so ``auth_event`` is rebuilt the way 0026 rebuilt
``rule_capture``: the old table is renamed aside, the new one created with the wider CHECK, every
row copied across in ``id`` order with every column unchanged, and the old one dropped. Its two
append-only triggers are recreated from their own stored SQL, byte for byte. No other table refers
to ``auth_event``.

Live-data rule: every row is kept exactly (the upgrade test compares them), and nothing is deleted
before the copy has been made inside the same transaction.

Downgrading drops ``access_token`` and rebuilds ``auth_event`` with the old CHECK. The three new
kinds have no place there, so their rows (which describe only the tokens just dropped) are left
out of the copy; every other event is kept.

Revision ID: 0040
Revises: 0039
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_KINDS = (
    "setup",
    "login",
    "login_failed",
    "lockout",
    "logout",
    "password_changed",
    "password_reset",
    "totp_begin",
    "totp_confirmed",
    "totp_disabled",
)
_NEW_KINDS = (*_OLD_KINDS, "token_created", "token_revoked", "mcp_call")
_COLUMNS = ("id", "occurred_at", "kind", "login_id", "detail")


def _kinds(kinds: tuple[str, ...]) -> str:
    return "kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"


def _rebuild_auth_event(kinds: tuple[str, ...], keep_where: str) -> None:
    attached = op.get_bind().execute(
        sa.text(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE tbl_name = 'auth_event' AND type IN ('index', 'trigger') AND sql IS NOT NULL "
            "ORDER BY type, name"
        )
    )
    saved = [(row[0], row[1], row[2]) for row in attached]
    for kind, name, _ in saved:
        op.execute(f"DROP {kind.upper()} {name}")
    op.execute("ALTER TABLE auth_event RENAME TO auth_event_old")
    op.create_table(
        "auth_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("login_id", sa.Integer(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.CheckConstraint(_kinds(kinds), name=op.f("ck_auth_event_kind_known")),
        sa.ForeignKeyConstraint(
            ["login_id"], ["login.id"], name=op.f("fk_auth_event_login_id_login")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_event")),
    )
    names = ", ".join(_COLUMNS)
    op.execute(
        f"INSERT INTO auth_event ({names}) SELECT {names} FROM auth_event_old "  # noqa: S608
        f"WHERE {keep_where} ORDER BY id"
    )
    op.execute("DROP TABLE auth_event_old")
    for _, _, sql in saved:
        op.execute(sql)


def upgrade() -> None:
    op.create_table(
        "access_token",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("login_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("length(trim(label)) > 0", name=op.f("ck_access_token_label_not_blank")),
        sa.CheckConstraint(
            "length(token_hash) = 64", name=op.f("ck_access_token_token_hash_sha256")
        ),
        sa.ForeignKeyConstraint(
            ["login_id"], ["login.id"], name=op.f("fk_access_token_login_id_login")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_token")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_access_token_token_hash")),
    )
    _rebuild_auth_event(_NEW_KINDS, "1 = 1")


def downgrade() -> None:
    _rebuild_auth_event(_OLD_KINDS, _kinds(_OLD_KINDS))
    op.drop_table("access_token")
