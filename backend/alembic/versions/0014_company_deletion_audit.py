"""Add platform-level company_deletion_audits table and company-scoped ledger delete guard.

Revision ID: 0014_company_deletion_audit
Revises: 0013_create_stock_transfers
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa

revision = "0014_company_deletion_audit"
down_revision = "0013_create_stock_transfers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "company_deletion_audits",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("deleted_company_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("deleted_company_code", sa.String(length=50), nullable=False),
        sa.Column("deleted_company_name", sa.String(length=200), nullable=False),
        sa.Column("initiated_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("initiated_by_email", sa.String(length=255), nullable=False),
        sa.Column("result", sa.String(length=20), nullable=False),
        sa.Column("deleted_counts", sa.JSON(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_company_deletion_audits_deleted_company_id",
        "company_deletion_audits",
        ["deleted_company_id"],
    )
    op.create_index(
        "ix_company_deletion_audits_initiated_by_user_id",
        "company_deletion_audits",
        ["initiated_by_user_id"],
    )
    op.create_index(
        "ix_company_deletion_audits_created_at",
        "company_deletion_audits",
        ["created_at"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Preserve normal UPDATE/DELETE immutability on stock_ledger.
        # Allow DELETE ONLY when explicitly scoped to a single company inside
        # a company-deletion transaction using transaction-local SET LOCAL flags.
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_stock_ledger_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE'
                   AND current_setting('stockpilot.allow_company_ledger_delete', true) = 'true'
                   AND OLD.company_id::text = current_setting('stockpilot.deleting_company_id', true) THEN
                    RETURN OLD;
                END IF;
                RAISE EXCEPTION 'stock_ledger is immutable: % operations are not allowed', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_stock_ledger_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'stock_ledger is immutable: % operations are not allowed', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )

    op.drop_index("ix_company_deletion_audits_created_at", table_name="company_deletion_audits")
    op.drop_index("ix_company_deletion_audits_initiated_by_user_id", table_name="company_deletion_audits")
    op.drop_index("ix_company_deletion_audits_deleted_company_id", table_name="company_deletion_audits")
    op.drop_table("company_deletion_audits")
