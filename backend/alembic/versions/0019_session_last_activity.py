"""Add throttled last_activity_at column to sessions for G-17 Active Sessions Management.

Revision ID: 0019_session_last_activity
Revises: 0018_create_audit_events
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_session_last_activity"
down_revision: str | None = "0018_create_audit_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sessions", "last_activity_at")
