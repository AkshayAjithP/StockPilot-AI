"""Make users.company_id nullable for platform-level superadmin

Revision ID: 0009_superadmin_nullable_company
Revises: 0008_user_warehouse_assignments
Create Date: 2026-12-20 09:35:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_superadmin_nullable_company"
down_revision: str | None = "0008_user_warehouse_assignments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("users", "company_id", existing_type=sa.Uuid(), nullable=True)
    op.execute("UPDATE users SET company_id = NULL WHERE role = 'superadmin'")
    op.create_check_constraint(
        "ck_users_role_company_consistency",
        "users",
        "(role = 'superadmin' AND company_id IS NULL) OR (role != 'superadmin' AND company_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_role_company_consistency", "users", type_="check")
