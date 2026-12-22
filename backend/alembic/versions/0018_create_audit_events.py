"""Create immutable append-only audit_events table for G-05.

Revision ID: 0018_create_audit_events
Revises: 0017_invitations_and_resets
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_create_audit_events"
down_revision: str | None = "0017_invitations_and_resets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_email_snapshot", sa.String(length=255), nullable=True),
        sa.Column("actor_role_snapshot", sa.String(length=50), nullable=True),
        sa.Column("company_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("company_name_snapshot", sa.String(length=200), nullable=True),
        sa.Column("warehouse_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=100), nullable=True),
        sa.Column("entity_label", sa.String(length=255), nullable=True),
        sa.Column(
            "outcome",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'SUCCESS'"),
        ),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "source",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'API'"),
        ),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("changes_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("event_id", name="uq_audit_events_event_id"),
        sa.CheckConstraint("outcome IN ('SUCCESS', 'FAILURE')", name="ck_audit_events_outcome_valid"),
        sa.CheckConstraint("source IN ('API', 'SYSTEM', 'WORKER')", name="ck_audit_events_source_valid"),
    )
    op.create_index("ix_audit_events_event_id", "audit_events", ["event_id"], unique=True)
    op.create_index("ix_audit_events_request_id", "audit_events", ["request_id"], unique=False)
    op.create_index("ix_audit_events_occurred_id", "audit_events", ["occurred_at", "id"], unique=False)
    op.create_index("ix_audit_events_company_occurred", "audit_events", ["company_id", "occurred_at"], unique=False)
    op.create_index("ix_audit_events_warehouse_occurred", "audit_events", ["warehouse_id", "occurred_at"], unique=False)
    op.create_index("ix_audit_events_actor_occurred", "audit_events", ["actor_user_id", "occurred_at"], unique=False)
    op.create_index("ix_audit_events_action_occurred", "audit_events", ["action", "occurred_at"], unique=False)
    op.create_index("ix_audit_events_entity", "audit_events", ["entity_type", "entity_id"], unique=False)

    # PostgreSQL append-only immutability trigger (no general bypass flag)
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_events_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit_events is append-only: % operations are not allowed', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_audit_events_immutable
            BEFORE UPDATE OR DELETE ON audit_events
            FOR EACH ROW
            EXECUTE FUNCTION prevent_audit_events_mutation();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_events_mutation();")

    op.drop_index("ix_audit_events_entity", table_name="audit_events")
    op.drop_index("ix_audit_events_action_occurred", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_occurred", table_name="audit_events")
    op.drop_index("ix_audit_events_warehouse_occurred", table_name="audit_events")
    op.drop_index("ix_audit_events_company_occurred", table_name="audit_events")
    op.drop_index("ix_audit_events_occurred_id", table_name="audit_events")
    op.drop_index("ix_audit_events_request_id", table_name="audit_events")
    op.drop_index("ix_audit_events_event_id", table_name="audit_events")
    op.drop_table("audit_events")
