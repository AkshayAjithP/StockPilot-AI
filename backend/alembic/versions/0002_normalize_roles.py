"""Normalize legacy admin role value to superadmin

Revision ID: 0002_normalize_roles
Revises: 0001_initial_auth
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "0002_normalize_roles"
down_revision: Union[str, None] = "0001_initial_auth"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'superadmin' WHERE role = 'admin'")


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'superadmin'")
