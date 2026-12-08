"""The ``asset_class`` Assumption scope (ADR-0030 section 10).

One change, and it touches no row: ``assumption.scope_type`` admits ``asset_class`` beside
``household``, ``category`` and ``member``, so an ``asset_class_return`` can be stated per asset
class (``scope_ref`` holds the label key). ADR-0016 expected a new scope to need no schema change,
but ``scope_type`` carries a CHECK, and a CHECK cannot be altered in place in SQLite. The table is
rebuilt the way 0041 rebuilt ``transaction``: the old one is renamed aside, the new one created,
every row copied across in ``id`` order with every column unchanged, and the old one dropped, all in
one transaction. Its two partial unique indexes are recreated from their own stored SQL, byte for
byte. Nothing refers to ``assumption``, and it has no triggers.

Live-data rule: every row is kept exactly (the upgrade test compares them). No row uses the new
scope yet; the seed (``ASSUMPTION_SEED_VERSION`` 3) writes the asset-class returns at start-up.

Downgrading rebuilds the table as it was. An Assumption at ``asset_class`` scope has no place in the
old schema, so it is left out of the copy: a rollback past this revision keeps every other row
(the seed writes them again on the next upgrade). Saved runs hold their own snapshot, so none
changes.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    "id",
    "scenario_id",
    "key",
    "scope_type",
    "scope_ref",
    "value_rate_ppm",
    "value_int",
    "value_minor",
    "value_ccy",
)


def _detach() -> list[tuple[str, str, str]]:
    """The table's indexes as stored, dropped so the table can be renamed aside."""
    attached = op.get_bind().execute(
        sa.text(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE tbl_name = 'assumption' AND type IN ('index', 'trigger') AND sql IS NOT NULL "
            "ORDER BY type, name"
        )
    )
    saved = [(row[0], row[1], row[2]) for row in attached]
    for kind, name, _ in saved:
        op.execute(f"DROP {kind.upper()} {name}")
    return saved


def _rebuild(scopes: tuple[str, ...], keep_where: str) -> None:
    saved = _detach()
    op.execute("ALTER TABLE assumption RENAME TO assumption_old")
    listed = ", ".join(f"'{s}'" for s in scopes)
    op.create_table(
        "assumption",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=True),
        sa.Column("key", sa.String(length=50), nullable=False),
        sa.Column("scope_type", sa.String(length=20), nullable=False),
        sa.Column("scope_ref", sa.String(length=50), nullable=False),
        sa.Column("value_rate_ppm", sa.Integer(), nullable=True),
        sa.Column("value_int", sa.Integer(), nullable=True),
        sa.Column("value_minor", sa.BigInteger(), nullable=True),
        sa.Column("value_ccy", sa.String(length=3), nullable=True),
        sa.CheckConstraint(
            f"scope_type IN ({listed})", name=op.f("ck_assumption_scope_type_known")
        ),
        sa.CheckConstraint(
            "(scope_type = 'household') = (scope_ref = '')",
            name=op.f("ck_assumption_scope_ref_matches_type"),
        ),
        sa.CheckConstraint(
            "(value_rate_ppm IS NOT NULL) + (value_int IS NOT NULL) "
            "+ (value_minor IS NOT NULL) = 1",
            name=op.f("ck_assumption_one_value"),
        ),
        sa.CheckConstraint(
            "(value_minor IS NULL) = (value_ccy IS NULL)", name=op.f("ck_assumption_money_pair")
        ),
        sa.CheckConstraint(
            "value_ccy IS NULL OR length(value_ccy) = 3", name=op.f("ck_assumption_value_ccy_len")
        ),
        sa.CheckConstraint(
            "value_rate_ppm IS NULL OR (value_rate_ppm > -1000000 AND value_rate_ppm <= 1000000)",
            name=op.f("ck_assumption_rate_in_range"),
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"], ["scenario.id"], name=op.f("fk_assumption_scenario_id_scenario")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assumption")),
    )
    names = ", ".join(_COLUMNS)
    op.execute(
        f"INSERT INTO assumption ({names}) SELECT {names} FROM assumption_old "  # noqa: S608
        f"WHERE {keep_where} ORDER BY id"
    )
    op.execute("DROP TABLE assumption_old")
    for _, _, sql in saved:
        op.execute(sql)


def upgrade() -> None:
    _rebuild(("household", "category", "member", "asset_class"), "1 = 1")


def downgrade() -> None:
    _rebuild(("household", "category", "member"), "scope_type <> 'asset_class'")
