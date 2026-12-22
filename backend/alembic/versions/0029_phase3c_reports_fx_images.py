"""Phase 3C: Exchange rates, scheduled reports (G-23), and product image metadata (G-24).

Revision ID: 0029_phase3c_reports_fx_images
Revises: 0028_tracking_traceability
Create Date: 2026-12-22
"""

from alembic import op
import sqlalchemy as sa

revision = "0029_phase3c_reports_fx_images"
down_revision = "0028_tracking_traceability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exchange_rates",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("quote_currency", sa.String(length=3), nullable=False),
        sa.Column("rate", sa.Numeric(18, 6), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False, server_default="MANUAL"),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "base_currency", "quote_currency", "effective_date", name="uq_exchange_rates_comp_pair_date"),
        sa.CheckConstraint("rate > 0", name="ck_exchange_rates_positive"),
    )
    op.create_index("ix_exchange_rates_company_id", "exchange_rates", ["company_id"])
    op.create_index("ix_exchange_rates_company_date", "exchange_rates", ["company_id", "effective_date"])

    op.create_table(
        "report_schedules",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("report_type", sa.String(length=50), nullable=False),
        sa.Column("frequency", sa.String(length=20), nullable=False, server_default="DAILY"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("filters_json", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("frequency IN ('DAILY', 'WEEKLY', 'MONTHLY')", name="ck_report_schedules_freq_valid"),
    )
    op.create_index("ix_report_schedules_company_id", "report_schedules", ["company_id"])
    op.create_index("ix_report_schedules_company_active", "report_schedules", ["company_id", "is_active"])

    op.create_table(
        "report_schedule_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("schedule_id", sa.Uuid(as_uuid=True), sa.ForeignKey("report_schedules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("occurrence_key", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("file_name", sa.String(length=200), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("schedule_id", "occurrence_key", name="uq_report_schedule_runs_occ"),
        sa.CheckConstraint("status IN ('PENDING', 'COMPLETED', 'FAILED')", name="ck_report_schedule_runs_status"),
    )
    op.create_index("ix_report_schedule_runs_schedule_id", "report_schedule_runs", ["schedule_id"])
    op.create_index("ix_report_schedule_runs_company_id", "report_schedule_runs", ["company_id"])
    op.create_index("ix_report_schedule_runs_company_started", "report_schedule_runs", ["company_id", "started_at"])

    # G-24: Product image metadata (binary stored via pluggable storage backend, never in PostgreSQL)
    op.add_column("products", sa.Column("image_storage_key", sa.String(length=255), nullable=True))
    op.add_column("products", sa.Column("image_content_type", sa.String(length=64), nullable=True))
    op.add_column("products", sa.Column("image_size_bytes", sa.Integer(), nullable=True))
    op.add_column("products", sa.Column("image_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "image_updated_at")
    op.drop_column("products", "image_size_bytes")
    op.drop_column("products", "image_content_type")
    op.drop_column("products", "image_storage_key")

    op.drop_index("ix_report_schedule_runs_company_started", table_name="report_schedule_runs")
    op.drop_index("ix_report_schedule_runs_company_id", table_name="report_schedule_runs")
    op.drop_index("ix_report_schedule_runs_schedule_id", table_name="report_schedule_runs")
    op.drop_table("report_schedule_runs")

    op.drop_index("ix_report_schedules_company_active", table_name="report_schedules")
    op.drop_index("ix_report_schedules_company_id", table_name="report_schedules")
    op.drop_table("report_schedules")

    op.drop_index("ix_exchange_rates_company_date", table_name="exchange_rates")
    op.drop_index("ix_exchange_rates_company_id", table_name="exchange_rates")
    op.drop_table("exchange_rates")
