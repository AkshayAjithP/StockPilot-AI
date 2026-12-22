"""Add login_throttle_buckets table for shared login rate limiting and lockout.

Revision ID: 0015_login_throttle_buckets
Revises: 0014_company_deletion_audit
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015_login_throttle_buckets"
down_revision: str | None = "0014_company_deletion_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "login_throttle_buckets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "failed_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("scope", "key_hash", name="uq_login_throttle_scope_key_hash"),
        sa.CheckConstraint("scope IN ('account', 'ip')", name="ck_login_throttle_scope_valid"),
        sa.CheckConstraint(
            "failed_attempts >= 0", name="ck_login_throttle_failed_attempts_non_negative"
        ),
    )
    op.create_index(
        "ix_login_throttle_expires_at",
        "login_throttle_buckets",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_login_throttle_locked_until",
        "login_throttle_buckets",
        ["locked_until"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_login_throttle_locked_until", table_name="login_throttle_buckets")
    op.drop_index("ix_login_throttle_expires_at", table_name="login_throttle_buckets")
    op.drop_table("login_throttle_buckets")
