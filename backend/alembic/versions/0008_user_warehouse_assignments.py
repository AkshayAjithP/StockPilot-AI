"""Create user_warehouse_assignments table

Revision ID: 0008_user_warehouse_assignments
Revises: 0007_extend_companies
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_user_warehouse_assignments"
down_revision: Union[str, None] = "0007_extend_companies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_warehouse_assignments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "warehouse_id", name="uq_user_warehouse_assignment"),
    )
    op.create_index(
        op.f("ix_user_warehouse_assignments_user_id"),
        "user_warehouse_assignments",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_warehouse_assignments_warehouse_id"),
        "user_warehouse_assignments",
        ["warehouse_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_user_warehouse_assignments_warehouse_id"),
        table_name="user_warehouse_assignments",
    )
    op.drop_index(
        op.f("ix_user_warehouse_assignments_user_id"),
        table_name="user_warehouse_assignments",
    )
    op.drop_table("user_warehouse_assignments")
