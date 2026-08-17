"""Patient-specific blood requests fields and lifecycle status enum support

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-08-15 13:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c["name"] for c in inspector.get_columns("blood_requests")}

    # Convert status & priority columns to VARCHAR(50) if they are ENUM
    op.execute("ALTER TABLE blood_requests ALTER COLUMN priority TYPE VARCHAR(50) USING priority::varchar")
    op.execute("ALTER TABLE blood_requests ALTER COLUMN status TYPE VARCHAR(50) USING status::varchar")

    if "patient_id" not in existing_cols:
        op.add_column("blood_requests", sa.Column("patient_id", sa.String(100), nullable=True))
    if "patient_name" not in existing_cols:
        op.add_column("blood_requests", sa.Column("patient_name", sa.String(200), nullable=True))
    if "created_by_user_id" not in existing_cols:
        op.add_column(
            "blood_requests",
            sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            "fk_blood_requests_created_by_user_id",
            "blood_requests",
            "users",
            ["created_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index("ix_blood_requests_created_by_user_id", "blood_requests", ["created_by_user_id"])
    if "relationship_to_patient" not in existing_cols:
        op.add_column("blood_requests", sa.Column("relationship_to_patient", sa.String(100), nullable=True))
    if "contact_number" not in existing_cols:
        op.add_column("blood_requests", sa.Column("contact_number", sa.String(50), nullable=True))
    if "additional_notes" not in existing_cols:
        op.add_column("blood_requests", sa.Column("additional_notes", sa.String(500), nullable=True))
    if "hospital_verified" not in existing_cols:
        op.add_column(
            "blood_requests",
            sa.Column("hospital_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index("ix_blood_requests_hospital_verified", "blood_requests", ["hospital_verified"])
    if "hospital_verified_at" not in existing_cols:
        op.add_column("blood_requests", sa.Column("hospital_verified_at", sa.DateTime(timezone=True), nullable=True))
    if "hospital_verified_by_user_id" not in existing_cols:
        op.add_column(
            "blood_requests",
            sa.Column("hospital_verified_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            "fk_blood_requests_hospital_verified_by_user_id",
            "blood_requests",
            "users",
            ["hospital_verified_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
    if "fulfilled_at" not in existing_cols:
        op.add_column("blood_requests", sa.Column("fulfilled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_cols = {c["name"] for c in inspector.get_columns("blood_requests")}

    if "hospital_verified" in existing_cols:
        op.drop_index("ix_blood_requests_hospital_verified", table_name="blood_requests")
    if "created_by_user_id" in existing_cols:
        op.drop_index("ix_blood_requests_created_by_user_id", table_name="blood_requests")
        op.drop_constraint("fk_blood_requests_created_by_user_id", "blood_requests", type_="foreignkey")
    if "hospital_verified_by_user_id" in existing_cols:
        op.drop_constraint("fk_blood_requests_hospital_verified_by_user_id", "blood_requests", type_="foreignkey")

    for col in [
        "fulfilled_at",
        "hospital_verified_by_user_id",
        "hospital_verified_at",
        "hospital_verified",
        "additional_notes",
        "contact_number",
        "relationship_to_patient",
        "created_by_user_id",
        "patient_name",
        "patient_id",
    ]:
        if col in existing_cols:
            op.drop_column("blood_requests", col)
