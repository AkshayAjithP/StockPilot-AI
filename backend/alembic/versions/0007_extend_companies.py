"""Extend companies table with code and profile fields

Revision ID: 0007_extend_companies
Revises: 0006_create_suppliers
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_extend_companies"
down_revision: Union[str, None] = "0006_create_suppliers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("code", sa.String(length=50), nullable=True))
    op.add_column("companies", sa.Column("email", sa.String(length=255), nullable=True))
    op.add_column("companies", sa.Column("phone", sa.String(length=50), nullable=True))
    op.add_column("companies", sa.Column("website", sa.String(length=255), nullable=True))
    op.add_column("companies", sa.Column("tax_id", sa.String(length=100), nullable=True))
    op.add_column("companies", sa.Column("address", sa.String(length=500), nullable=True))
    op.add_column("companies", sa.Column("city", sa.String(length=100), nullable=True))
    op.add_column("companies", sa.Column("state", sa.String(length=100), nullable=True))
    op.add_column("companies", sa.Column("postal_code", sa.String(length=30), nullable=True))
    op.add_column("companies", sa.Column("country", sa.String(length=100), nullable=True))
    op.add_column("companies", sa.Column("description", sa.Text(), nullable=True))

    # Backfill code for any existing company records without altering existing IDs or relationships
    op.execute("UPDATE companies SET code = UPPER(slug) WHERE code IS NULL")

    op.alter_column("companies", "code", existing_type=sa.String(length=50), nullable=False)
    op.create_index(op.f("ix_companies_code"), "companies", ["code"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_companies_code"), table_name="companies")
    op.drop_column("companies", "description")
    op.drop_column("companies", "country")
    op.drop_column("companies", "postal_code")
    op.drop_column("companies", "state")
    op.drop_column("companies", "city")
    op.drop_column("companies", "address")
    op.drop_column("companies", "tax_id")
    op.drop_column("companies", "website")
    op.drop_column("companies", "phone")
    op.drop_column("companies", "email")
    op.drop_column("companies", "code")
