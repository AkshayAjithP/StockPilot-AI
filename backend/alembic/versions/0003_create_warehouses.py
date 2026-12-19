"""Create warehouses table

Revision ID: 0003_create_warehouses
Revises: 0002_normalize_roles
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_create_warehouses"
down_revision: Union[str, None] = "0002_normalize_roles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "warehouses",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "code", name="uq_warehouses_company_code"),
    )
    op.create_index(op.f("ix_warehouses_company_id"), "warehouses", ["company_id"], unique=False)
    op.create_index(op.f("ix_warehouses_code"), "warehouses", ["code"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_warehouses_code"), table_name="warehouses")
    op.drop_index(op.f("ix_warehouses_company_id"), table_name="warehouses")
    op.drop_table("warehouses")
