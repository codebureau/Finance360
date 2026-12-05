"""Import profiles and Import targets (ADR-0036 sections 2, 3 and 4).

Three changes, none of which touches a row's content:

* ``import`` gains ``profile_key`` and ``profile_version`` (nullable, appended): the Import profile
  and version a column file was read with. Every existing Import stays null.
* ``document_profile`` gains ``kind`` (``document`` | ``import``), appended last, every existing row
  ``document``. Its unique constraint becomes (``kind``, ``key``, ``version``) and its one-active-
  per-key index becomes one per (``kind``, ``key``). A table constraint cannot be altered in place,
  so the table is rebuilt the way 0026 and 0040 rebuilt theirs: the old one is renamed aside, the
  new one created, every row copied across in ``id`` order with every column unchanged, and the old
  one dropped. The two append-only triggers are recreated from their own stored SQL, byte for
  byte, and a third trigger pins ``kind`` (a row's kind never changes).
* ``transaction.kind_fits_stream`` admits the five new cash kinds (``concessional_contribution``,
  ``non_concessional_contribution``, ``division_293_release``, ``roll_in``, ``roll_out``), and
  ``transaction.kind`` widens to 40 characters for them. A CHECK cannot be widened in place, so the
  table is rebuilt the same way, with its four indexes and six triggers recreated byte for byte.
  No other table refers to ``transaction`` (only its own ``superseded_by_id``).

Live-data rule: every row is kept exactly (the upgrade test compares them), and nothing is deleted
before the copy has been made inside the same transaction.

Downgrading rebuilds both tables as they were and drops the ``import`` columns. A Transaction of a
new kind, and a ``document_profile`` row of kind ``import``, have no place in the old schema, so
they are left out of the copy: a rollback past this revision that must keep them restores a Backup
instead (the release notes say so).

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_CASH = (
    "deposit",
    "withdrawal",
    "trade_settlement",
    "distribution",
    "interest",
    "fee",
    "opening_balance",
)
_NEW_CASH = (
    *_OLD_CASH,
    "concessional_contribution",
    "non_concessional_contribution",
    "division_293_release",
    "roll_in",
    "roll_out",
)
_TRADE = ("buy", "sell", "opening_balance")
_TRANSACTION_COLUMNS = (
    "id",
    "account_id",
    "stream",
    "import_id",
    "row_no",
    "occurred_on",
    "kind",
    "instrument_id",
    "quantity",
    "unit_price",
    "unit_price_ccy",
    "fee_minor",
    "fee_ccy",
    "amount_minor",
    "amount_ccy",
    "recorded_at",
    "superseded_at",
    "superseded_by_id",
)
_PROFILE_COLUMNS = (
    "id",
    "key",
    "version",
    "target",
    "profile_json",
    "source",
    "proposed_by",
    "proposed_token_id",
    "created_at",
    "test_document_id",
    "test_document_sha256",
    "test_snapshot",
    "ai_log_id",
    "activated_at",
    "activated_by",
    "ended_at",
    "ended_by",
    "ended_reason",
)


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _detach(table: str) -> list[tuple[str, str, str]]:
    """The table's indexes and triggers as stored, dropped so the table can be renamed aside."""
    attached = op.get_bind().execute(
        sa.text(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE tbl_name = :t AND type IN ('index', 'trigger') AND sql IS NOT NULL "
            "ORDER BY type, name"
        ),
        {"t": table},
    )
    saved = [(row[0], row[1], row[2]) for row in attached]
    for kind, name, _ in saved:
        op.execute(f"DROP {kind.upper()} {name}")
    return saved


# --- transaction -----------------------------------------------------------------------------


def _rebuild_transaction(cash: tuple[str, ...], kind_length: int, keep_where: str) -> None:
    saved = _detach("transaction")
    op.execute('ALTER TABLE "transaction" RENAME TO transaction_old')
    op.create_table(
        "transaction",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("stream", sa.String(length=10), nullable=False),
        sa.Column("import_id", sa.Integer(), nullable=True),
        sa.Column("row_no", sa.Integer(), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=kind_length), nullable=False),
        sa.Column("instrument_id", sa.Integer(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=True),
        sa.Column("unit_price", sa.Integer(), nullable=True),
        sa.Column("unit_price_ccy", sa.String(length=3), nullable=True),
        sa.Column("fee_minor", sa.BigInteger(), nullable=True),
        sa.Column("fee_ccy", sa.String(length=3), nullable=True),
        sa.Column("amount_minor", sa.BigInteger(), nullable=True),
        sa.Column("amount_ccy", sa.String(length=3), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(), nullable=True),
        sa.Column("superseded_by_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            f"(stream = 'trade' AND kind IN ({_in(_TRADE)}))"
            f" OR (stream = 'cash' AND kind IN ({_in(cash)}))",
            name=op.f("ck_transaction_kind_fits_stream"),
        ),
        sa.CheckConstraint(
            "stream <> 'trade' OR quantity IS NOT NULL",
            name=op.f("ck_transaction_trade_has_quantity"),
        ),
        sa.CheckConstraint(
            "stream <> 'cash' OR amount_minor IS NOT NULL",
            name=op.f("ck_transaction_cash_has_amount"),
        ),
        sa.CheckConstraint(
            "(fee_minor IS NULL) = (fee_ccy IS NULL)"
            " AND (amount_minor IS NULL) = (amount_ccy IS NULL)",
            name=op.f("ck_transaction_money_pairs"),
        ),
        sa.CheckConstraint(
            "(unit_price IS NULL) = (unit_price_ccy IS NULL)",
            name=op.f("ck_transaction_unit_price_pair"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["account.id"], name=op.f("fk_transaction_account_id_account")
        ),
        sa.ForeignKeyConstraint(
            ["import_id"], ["import.id"], name=op.f("fk_transaction_import_id_import")
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id"],
            ["instrument.id"],
            name=op.f("fk_transaction_instrument_id_instrument"),
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id"],
            ["transaction.id"],
            name=op.f("fk_transaction_superseded_by_id_transaction"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction")),
    )
    names = ", ".join(_TRANSACTION_COLUMNS)
    op.execute(
        f'INSERT INTO "transaction" ({names}) SELECT {names} FROM transaction_old '  # noqa: S608
        f"WHERE {keep_where} ORDER BY id"
    )
    op.execute("DROP TABLE transaction_old")
    for _, _, sql in saved:  # the indexes, then the triggers: as 0014 made them
        op.execute(sql)


# --- document_profile ------------------------------------------------------------------------


def _rebuild_document_profile(*, with_kind: bool) -> None:
    # The active index and the kind trigger are made again below, not from their stored SQL.
    saved = [
        s
        for s in _detach("document_profile")
        if s[1] not in ("uq_document_profile_active", "document_profile_kind_fixed")
    ]
    op.execute("ALTER TABLE document_profile RENAME TO document_profile_old")
    unique = ("kind", "key", "version") if with_kind else ("key", "version")
    columns = [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("target", sa.String(length=64), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("proposed_by", sa.String(length=100), nullable=False),
        sa.Column("proposed_token_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("test_document_id", sa.Integer(), nullable=False),
        sa.Column("test_document_sha256", sa.String(length=64), nullable=False),
        sa.Column("test_snapshot", sa.JSON(), nullable=False),
        sa.Column("ai_log_id", sa.Integer(), nullable=True),
        sa.Column("activated_at", sa.DateTime(), nullable=True),
        sa.Column("activated_by", sa.String(length=100), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("ended_by", sa.String(length=100), nullable=True),
        sa.Column("ended_reason", sa.String(length=20), nullable=True),
    ]
    constraints: list[sa.schema.SchemaItem] = [
        sa.CheckConstraint(
            "source IN ('pasted', 'mcp', 'ai')", name=op.f("ck_document_profile_source_known")
        ),
        sa.CheckConstraint(
            "length(test_document_sha256) = 64", name=op.f("ck_document_profile_test_sha256_length")
        ),
        sa.CheckConstraint(
            "json_valid(profile_json)", name=op.f("ck_document_profile_profile_json_valid")
        ),
        sa.CheckConstraint(
            "json_valid(test_snapshot)", name=op.f("ck_document_profile_test_snapshot_valid")
        ),
        sa.CheckConstraint(
            "(activated_at IS NULL) = (activated_by IS NULL)",
            name=op.f("ck_document_profile_activated_together"),
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)"
            " AND (ended_at IS NULL) = (ended_reason IS NULL)",
            name=op.f("ck_document_profile_ended_together"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_profile")),
        sa.UniqueConstraint(*unique, name=op.f(f"uq_document_profile_{unique[0]}")),
    ]
    if with_kind:  # appended last, so every existing column keeps its place
        columns.append(
            sa.Column("kind", sa.String(length=10), nullable=False, server_default="document")
        )
        constraints.append(
            sa.CheckConstraint(
                "kind IN ('document', 'import')", name=op.f("ck_document_profile_kind_known")
            )
        )
    op.create_table("document_profile", *columns, *constraints)
    names = ", ".join(_PROFILE_COLUMNS)
    if with_kind:
        op.execute(
            f"INSERT INTO document_profile ({names}, kind) "  # noqa: S608
            f"SELECT {names}, 'document' FROM document_profile_old ORDER BY id"
        )
    else:
        op.execute(
            f"INSERT INTO document_profile ({names}) SELECT {names} FROM document_profile_old "  # noqa: S608
            "WHERE kind = 'document' ORDER BY id"
        )
    op.execute("DROP TABLE document_profile_old")
    for _, _, sql in saved:  # the two append-only triggers, byte for byte
        op.execute(sql)
    op.create_index(
        "uq_document_profile_active",
        "document_profile",
        ["kind", "key"] if with_kind else ["key"],
        unique=True,
        sqlite_where=sa.text("activated_at IS NOT NULL AND ended_at IS NULL"),
    )
    if with_kind:
        op.execute(
            "CREATE TRIGGER document_profile_kind_fixed BEFORE UPDATE ON document_profile "
            "WHEN NEW.kind IS NOT OLD.kind "
            "BEGIN SELECT RAISE(ABORT, 'document_profile is append-only'); END"
        )


def upgrade() -> None:
    op.add_column("import", sa.Column("profile_key", sa.String(length=64), nullable=True))
    op.add_column("import", sa.Column("profile_version", sa.Integer(), nullable=True))
    _rebuild_document_profile(with_kind=True)
    _rebuild_transaction(_NEW_CASH, 40, "1 = 1")


def downgrade() -> None:
    _rebuild_transaction(_OLD_CASH, 20, f"stream = 'trade' OR kind IN ({_in(_OLD_CASH)})")
    _rebuild_document_profile(with_kind=False)
    op.execute("ALTER TABLE import DROP COLUMN profile_version")
    op.execute("ALTER TABLE import DROP COLUMN profile_key")
