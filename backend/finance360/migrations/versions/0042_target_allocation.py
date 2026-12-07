"""Target allocation and the concentration threshold (ADR-0030 section 9).

Additive only (live-data rule): one new table, ``target_allocation``, and one nullable column on
``household``, added with SQLite's own ``ADD COLUMN`` so the table is not rebuilt. Null means "not
entered": the service shows the labelled default, so every existing row behaves as before. Nothing
existing is touched. Downgrade drops the column and the table (a rollback needs no restore, but a
target the owner entered is lost).

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "target_allocation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dimension_key", sa.String(length=30), nullable=False),
        sa.Column("label_key", sa.String(length=50), nullable=False),
        sa.Column("weight_ppm", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "weight_ppm > 0 AND weight_ppm <= 1000000",
            name=op.f("ck_target_allocation_weight_range"),
        ),
        sa.ForeignKeyConstraint(
            ["dimension_key", "label_key"],
            ["exposure_label.dimension_key", "exposure_label.key"],
            name=op.f("fk_target_allocation_label"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_target_allocation")),
        sa.UniqueConstraint("dimension_key", "label_key", name=op.f("uq_target_allocation_label")),
    )
    op.execute(
        "ALTER TABLE household ADD COLUMN concentration_threshold_ppm INTEGER "
        "CONSTRAINT ck_household_concentration_threshold_range "
        "CHECK (concentration_threshold_ppm IS NULL OR "
        "(concentration_threshold_ppm > 0 AND concentration_threshold_ppm <= 1000000))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE household DROP COLUMN concentration_threshold_ppm")
    op.drop_table("target_allocation")
