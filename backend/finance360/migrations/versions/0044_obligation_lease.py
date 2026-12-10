"""Obligation, its lease terms and ``income_stream.sg_base`` (ADR-0037 sections 1, 2 and 5).

Additive only (live-data rule): two new tables, and one new column on ``income_stream`` that
SQLite adds in place (``ALTER TABLE ... ADD COLUMN`` with a constant default and a CHECK), so no
existing row is rewritten and every income stream keeps every value it had. Each existing stream
gets ``sg_base = 'after_packaging'``, the decided default; nothing reads it until #172. No
obligation exists until the household states one (the fixture loader writes the synthetic one).

Downgrading drops the two tables, which loses every stated lease (it is household-entered data that
the old schema has no place for), and drops the column in place. A rollback past this revision is a
restore from the backup taken before the upgrade, as for any revision that adds household data.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NULLABLE_MONEY = ("running_costs", "taxable_value")


def upgrade() -> None:
    op.create_table(
        "obligation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("kind_key", sa.String(length=30), nullable=False),
        sa.Column("member_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="existing", nullable=False),
        sa.Column("start_on", sa.Date(), nullable=True),
        sa.Column("end_on", sa.Date(), nullable=True),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_obligation_name_not_blank")),
        sa.CheckConstraint(
            "status IN ('existing', 'quote')", name=op.f("ck_obligation_status_known")
        ),
        sa.CheckConstraint(
            "start_on IS NULL OR end_on IS NULL OR end_on > start_on",
            name=op.f("ck_obligation_end_after"),
        ),
        sa.ForeignKeyConstraint(
            ["member_id"], ["member.id"], name=op.f("fk_obligation_member_id_member")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_obligation")),
    )
    op.create_table(
        "obligation_lease",
        sa.Column("obligation_id", sa.Integer(), nullable=False),
        sa.Column("income_stream_id", sa.Integer(), nullable=False),
        sa.Column("frequency", sa.String(length=12), nullable=False),
        sa.Column("payment_minor", sa.BigInteger(), nullable=False),
        sa.Column("payment_ccy", sa.String(length=3), nullable=False),
        sa.Column("pre_tax_portion_minor", sa.BigInteger(), nullable=False),
        sa.Column("pre_tax_portion_ccy", sa.String(length=3), nullable=False),
        sa.Column("post_tax_portion_minor", sa.BigInteger(), nullable=False),
        sa.Column("post_tax_portion_ccy", sa.String(length=3), nullable=False),
        sa.Column("running_costs_minor", sa.BigInteger(), nullable=True),
        sa.Column("running_costs_ccy", sa.String(length=3), nullable=True),
        sa.Column("residual_minor", sa.BigInteger(), nullable=False),
        sa.Column("residual_ccy", sa.String(length=3), nullable=False),
        sa.Column("taxable_value_minor", sa.BigInteger(), nullable=True),
        sa.Column("taxable_value_ccy", sa.String(length=3), nullable=True),
        sa.CheckConstraint(
            "frequency IN ('weekly', 'fortnightly', 'monthly')",
            name=op.f("ck_obligation_lease_frequency_known"),
        ),
        sa.CheckConstraint("payment_minor > 0", name=op.f("ck_obligation_lease_payment_positive")),
        sa.CheckConstraint(
            "pre_tax_portion_minor >= 0", name=op.f("ck_obligation_lease_pre_tax_not_negative")
        ),
        sa.CheckConstraint(
            "post_tax_portion_minor >= 0", name=op.f("ck_obligation_lease_post_tax_not_negative")
        ),
        sa.CheckConstraint(
            "residual_minor >= 0", name=op.f("ck_obligation_lease_residual_not_negative")
        ),
        sa.CheckConstraint(
            "length(payment_ccy) = 3", name=op.f("ck_obligation_lease_payment_ccy_len")
        ),
        sa.CheckConstraint(
            "length(pre_tax_portion_ccy) = 3",
            name=op.f("ck_obligation_lease_pre_tax_portion_ccy_len"),
        ),
        sa.CheckConstraint(
            "length(post_tax_portion_ccy) = 3",
            name=op.f("ck_obligation_lease_post_tax_portion_ccy_len"),
        ),
        sa.CheckConstraint(
            "length(residual_ccy) = 3", name=op.f("ck_obligation_lease_residual_ccy_len")
        ),
        *(
            c
            for name in _NULLABLE_MONEY
            for c in (
                sa.CheckConstraint(
                    f"({name}_minor IS NULL) = ({name}_ccy IS NULL)",
                    name=op.f(f"ck_obligation_lease_{name}_pair"),
                ),
                sa.CheckConstraint(
                    f"{name}_ccy IS NULL OR length({name}_ccy) = 3",
                    name=op.f(f"ck_obligation_lease_{name}_ccy_len"),
                ),
                sa.CheckConstraint(
                    f"{name}_minor IS NULL OR {name}_minor >= 0",
                    name=op.f(f"ck_obligation_lease_{name}_not_negative"),
                ),
            )
        ),
        sa.ForeignKeyConstraint(
            ["obligation_id"],
            ["obligation.id"],
            name=op.f("fk_obligation_lease_obligation_id_obligation"),
        ),
        sa.ForeignKeyConstraint(
            ["income_stream_id"],
            ["income_stream.id"],
            name=op.f("fk_obligation_lease_income_stream_id_income_stream"),
        ),
        sa.PrimaryKeyConstraint("obligation_id", name=op.f("pk_obligation_lease")),
    )
    op.add_column(
        "income_stream",
        sa.Column(
            "sg_base",
            sa.String(length=20),
            server_default="after_packaging",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("income_stream", "sg_base")
    op.drop_table("obligation_lease")
    op.drop_table("obligation")
