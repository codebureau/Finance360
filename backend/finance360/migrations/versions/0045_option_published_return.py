"""``super_statement_option.published_return_ppm`` (ADR-0040 section 2).

Additive only (live-data rule): one new nullable column, added in place with
``ALTER TABLE ... ADD COLUMN`` and a CHECK, so no existing row is rewritten and every option line
keeps every value it had (NULL: "not stated", which is not zero). It is deliberately not a batch
table rebuild: SQLite drops a table's triggers on a rebuild, and this table's append-only triggers
must survive. A new insert-time trigger keeps the figure an integer, as for the other columns.

Downgrading drops the column in place, which loses every Published return typed since (they are
household-entered); a rollback past this revision is a restore from the backup taken before the
upgrade, as for any revision that adds household data.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-23
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE super_statement_option ADD COLUMN published_return_ppm INTEGER "
        "CONSTRAINT ck_super_statement_option_published_return_range "
        "CHECK (published_return_ppm IS NULL "
        "OR (published_return_ppm > -1000000 AND published_return_ppm <= 1000000))"
    )
    op.execute(
        "CREATE TRIGGER super_statement_option_published_return_ppm_integer "
        "BEFORE INSERT ON super_statement_option "
        "WHEN NEW.published_return_ppm IS NOT NULL "
        "AND typeof(NEW.published_return_ppm) IS NOT 'integer' "
        "BEGIN SELECT RAISE(ABORT, "
        "'super_statement_option published_return_ppm must be an integer'); END"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER super_statement_option_published_return_ppm_integer")
    op.execute("ALTER TABLE super_statement_option DROP COLUMN published_return_ppm")
