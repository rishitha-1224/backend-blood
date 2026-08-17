"""Blood intelligence engine tables and extra operational columns

Revision ID: a1b2c3d4e5f6
Revises: 77d3c5ed7293
Create Date: 2026-08-14 23:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "77d3c5ed7293"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("donors", sa.Column("latitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("donors", sa.Column("longitude", sa.Numeric(9, 6), nullable=True))
    op.add_column(
        "hospitals",
        sa.Column("has_trauma", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "hospitals",
        sa.Column("surgical_volume_monthly", sa.Integer(), nullable=True),
    )

    op.create_table(
        "intelligence_daily_facts",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("fact_date", sa.Date(), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blood_group_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blood_component_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("demand_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("emergency_request_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_units_per_request", sa.Float(), nullable=False, server_default="0"),
        sa.Column("donations_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("issued_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expired_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("discarded_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reserved_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quarantined_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dispatched_units", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["blood_group_id"], ["blood_groups.id"]),
        sa.ForeignKeyConstraint(["blood_component_id"], ["blood_components.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "fact_date",
            "organization_id",
            "blood_group_id",
            "blood_component_id",
            name="uq_intelligence_daily_facts_grain",
        ),
    )
    op.create_index("ix_intelligence_daily_facts_fact_date", "intelligence_daily_facts", ["fact_date"])
    op.create_index("ix_intelligence_daily_facts_organization_id", "intelligence_daily_facts", ["organization_id"])

    op.create_table(
        "intelligence_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum("RUNNING", "COMPLETED", "FAILED", name="intelligencerunstatus"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.String(1000), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_intelligence_runs_organization_id", "intelligence_runs", ["organization_id"])

    op.create_table(
        "intelligence_predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("blood_group_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("blood_component_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("contributing_factors", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["intelligence_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["blood_group_id"], ["blood_groups.id"]),
        sa.ForeignKeyConstraint(["blood_component_id"], ["blood_components.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_intelligence_predictions_run_id", "intelligence_predictions", ["run_id"])
    op.create_index("ix_intelligence_predictions_organization_id", "intelligence_predictions", ["organization_id"])
    op.create_index("ix_intelligence_predictions_model_name", "intelligence_predictions", ["model_name"])


def downgrade() -> None:
    op.drop_table("intelligence_predictions")
    op.drop_table("intelligence_runs")
    op.drop_table("intelligence_daily_facts")
    op.drop_column("hospitals", "surgical_volume_monthly")
    op.drop_column("hospitals", "has_trauma")
    op.drop_column("donors", "longitude")
    op.drop_column("donors", "latitude")
    sa.Enum(name="intelligencerunstatus").drop(op.get_bind(), checkfirst=True)
