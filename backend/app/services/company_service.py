import logging
import secrets
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from sqlalchemy import delete, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Category,
    Company,
    CompanyDeletionAudit,
    CompanySettings,
    Customer,
    CycleCountLine,
    CycleCountSession,
    DocumentReversal,
    GoodsIssue,
    BinStockAllocation,
    ExchangeRate,
    GoodsIssueLine,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryBalance,
    InventoryBatch,
    InventoryCostBalance,
    InventorySerial,
    InventoryValuationMovement,
    Notification,
    Product,
    PurchaseOrder,
    PurchaseOrderHistory,
    PurchaseOrderLine,
    PurchaseOrderSequence,
    ReportSchedule,
    ReportScheduleRun,
    PurchaseReturn,
    PurchaseReturnLine,
    SalesReturn,
    SalesReturnLine,
    SalesOrder,
    SalesOrderHistory,
    SalesOrderLine,
    SalesOrderSequence,
    StockAdjustment,
    StockAdjustmentLine,
    StockAdjustmentRequest,
    StockLedgerEntry,
    StockTransfer,
    StockTransferDispatch,
    StockTransferDispatchLine,
    StockTransferHistory,
    StockTransferLine,
    StockTransferReceipt,
    StockTransferReceiptLine,
    StockTransferSequence,
    Supplier,
    SupplierProduct,
    User,
    UserInvitation,
    UserRole,
    UserSession,
    UserWarehouseAssignment,
    Warehouse,
    WarehouseBin,
    WarehouseZone,
)
from app.services.auth_service import ConflictError


class CompanyNotFoundError(Exception):
    """Raised when a company record does not exist."""


class SelfCompanyDeactivationError(Exception):
    """Raised when a Super Admin attempts to deactivate their own signed-in company."""


class CompanyDeletionValidationError(Exception):
    """Raised when company deletion confirmation or safety preconditions fail."""

    def __init__(self, message: str, *, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


class CompanyDeletionError(Exception):
    """Raised when an atomic company deletion fails and has been rolled back."""


def list_companies(
    db: Session,
    *,
    search: str | None = None,
    is_active: bool | None = None,
) -> list[Company]:
    stmt = select(Company)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Company.name.ilike(pattern),
                Company.code.ilike(pattern),
                Company.email.ilike(pattern),
                Company.city.ilike(pattern),
            )
        )

    if is_active is not None:
        stmt = stmt.where(Company.is_active == is_active)

    stmt = stmt.order_by(Company.created_at.desc(), Company.code.asc(), Company.id.asc())
    return list(db.execute(stmt).scalars().all())


def list_companies_paginated(
    db: Session,
    *,
    search: str | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Company], int, int]:
    from app.schemas.pagination import paginate_scalars

    stmt = select(Company)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Company.name.ilike(pattern),
                Company.code.ilike(pattern),
                Company.email.ilike(pattern),
                Company.city.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Company.is_active == is_active)

    col_map = {
        "name": Company.name,
        "code": Company.code,
        "created_at": Company.created_at,
    }
    col = col_map.get(sort_by, Company.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Company.code.asc(), Company.id.asc()),
    )


def get_company_by_id(db: Session, company_id: uuid.UUID) -> Company:
    company = db.execute(select(Company).where(Company.id == company_id)).scalar_one_or_none()
    if company is None:
        raise CompanyNotFoundError("Company not found.")
    return company


def _derive_unique_slug(db: Session, code: str) -> str:
    base_slug = code.strip().lower()[:90]
    existing = db.execute(select(Company.id).where(Company.slug == base_slug)).scalar_one_or_none()
    if existing is None:
        return base_slug
    suffix = secrets.token_hex(3)
    return f"{base_slug}-{suffix}"


def _revoke_company_sessions(db: Session, company_id: uuid.UUID) -> None:
    user_ids = select(User.id).where(User.company_id == company_id)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id.in_(user_ids), UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


def create_company(
    db: Session,
    *,
    code: str,
    name: str,
    is_active: bool,
    email: str | None,
    phone: str | None,
    website: str | None,
    tax_id: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    description: str | None,
) -> Company:
    normalized_code = code.strip().upper()
    existing = db.execute(
        select(Company.id).where(Company.code == normalized_code)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Company code '{normalized_code}' is already in use.")

    company = Company(
        code=normalized_code,
        name=name.strip(),
        slug=_derive_unique_slug(db, normalized_code),
        email=email,
        phone=phone,
        website=website,
        tax_id=tax_id,
        address=address,
        city=city,
        state=state,
        postal_code=postal_code,
        country=country,
        description=description,
        is_active=is_active,
    )
    db.add(company)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Company code '{normalized_code}' is already in use.") from exc

    db.refresh(company)
    return company


def update_company(
    db: Session,
    *,
    acting_company_id: uuid.UUID | None,
    company_id: uuid.UUID,
    code: str,
    name: str,
    is_active: bool,
    email: str | None,
    phone: str | None,
    website: str | None,
    tax_id: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    description: str | None,
) -> Company:
    if company_id == acting_company_id and not is_active:
        raise SelfCompanyDeactivationError(
            "You cannot deactivate the company you are currently signed in to."
        )

    company = get_company_by_id(db, company_id)
    normalized_code = code.strip().upper()

    if company.code != normalized_code:
        existing = db.execute(
            select(Company.id).where(
                Company.code == normalized_code,
                Company.id != company.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Company code '{normalized_code}' is already in use.")

    company.code = normalized_code
    company.name = name.strip()
    company.email = email
    company.phone = phone
    company.website = website
    company.tax_id = tax_id
    company.address = address
    company.city = city
    company.state = state
    company.postal_code = postal_code
    company.country = country
    company.description = description
    company.is_active = is_active
    db.add(company)

    if not is_active:
        _revoke_company_sessions(db, company.id)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Company code '{normalized_code}' is already in use.") from exc

    db.refresh(company)
    return company


def set_company_active_status(
    db: Session,
    *,
    acting_company_id: uuid.UUID | None,
    company_id: uuid.UUID,
    is_active: bool,
) -> Company:
    if company_id == acting_company_id and not is_active:
        raise SelfCompanyDeactivationError(
            "You cannot deactivate the company you are currently signed in to."
        )

    company = get_company_by_id(db, company_id)
    company.is_active = is_active
    db.add(company)

    if not is_active:
        _revoke_company_sessions(db, company.id)

    db.commit()
    db.refresh(company)
    return company


def list_company_deletion_audits(
    db: Session,
    *,
    limit: int = 100,
) -> list[CompanyDeletionAudit]:
    stmt = (
        select(CompanyDeletionAudit)
        .order_by(CompanyDeletionAudit.created_at.desc())
        .limit(max(1, min(limit, 500)))
    )
    return list(db.execute(stmt).scalars().all())


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _delete_self_referential_by_company(
    db: Session,
    model,
    parent_col,
    company_id: uuid.UUID,
) -> int:
    """Delete rows with a self-referencing FK from leaves up without UPDATEing rows."""
    total_deleted = 0
    while True:
        referenced_ids = (
            select(parent_col)
            .where(model.company_id == company_id, parent_col.is_not(None))
        )
        leaf_stmt = (
            delete(model)
            .where(
                model.company_id == company_id,
                ~model.id.in_(referenced_ids),
            )
        )
        res = db.execute(leaf_stmt)
        deleted_now = int(res.rowcount or 0)
        total_deleted += deleted_now
        if deleted_now == 0:
            break
    return total_deleted


def delete_company_with_cascade(
    db: Session,
    *,
    acting_user: User,
    company_id: uuid.UUID,
    confirmation_name: str,
) -> CompanyDeletionAudit:
    """Permanently delete a company and all company-owned data in a single atomic transaction.

    Preserves:
    - All Super Admin accounts (aborts if any Super Admin references this company).
    - All other companies and their records.
    - Normal stock_ledger immutability trigger (uses transaction-local SET LOCAL guard
      scoped strictly to this single company_id).
    - A platform-level CompanyDeletionAudit record surviving the deletion.
    """
    if acting_user.company_id == company_id:
        raise CompanyDeletionValidationError(
            "You cannot delete the company associated with your active account.",
            status_code=400,
        )

    stmt = select(Company).where(Company.id == company_id)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    company = db.execute(stmt).scalar_one_or_none()
    if company is None:
        raise CompanyNotFoundError("Company not found.")

    if confirmation_name != company.name:
        raise CompanyDeletionValidationError(
            "Confirmation name does not match the exact company name.",
            status_code=422,
        )

    # Critical safety guard: never delete a company referenced by any Super Admin account.
    sa_dep = db.scalar(
        select(User.id).where(
            User.company_id == company_id,
            User.role == UserRole.SUPERADMIN.value,
        )
    )
    if sa_dep is not None:
        raise CompanyDeletionValidationError(
            "Cannot delete this company because a Super Admin account references it.",
            status_code=409,
        )

    deleted_company_id = company.id
    deleted_company_code = company.code
    deleted_company_name = company.name
    now = datetime.now(timezone.utc)
    counts: dict[str, int] = {}

    try:
        user_ids = list(
            db.scalars(
                select(User.id).where(
                    User.company_id == deleted_company_id,
                    User.role != UserRole.SUPERADMIN.value,
                )
            ).all()
        )
        warehouse_ids = list(
            db.scalars(
                select(Warehouse.id).where(Warehouse.company_id == deleted_company_id)
            ).all()
        )

        # Cross-company guard: abort if another company's user is assigned to one of this company's warehouses
        if warehouse_ids:
            foreign_assignment = db.scalar(
                select(UserWarehouseAssignment.id)
                .join(User, User.id == UserWarehouseAssignment.user_id)
                .where(
                    UserWarehouseAssignment.warehouse_id.in_(warehouse_ids),
                    or_(User.company_id.is_(None), User.company_id != deleted_company_id),
                )
            )
            if foreign_assignment is not None:
                raise CompanyDeletionValidationError(
                    "Cannot delete company due to cross-company warehouse assignment references.",
                    status_code=409,
                )

        # 1. Authentication sessions for deleted users (guarantees immediate invalidation)
        if user_ids:
            counts["sessions"] = int(
                db.execute(delete(UserSession).where(UserSession.user_id.in_(user_ids))).rowcount or 0
            )
        else:
            counts["sessions"] = 0

        # 2. User-warehouse assignments
        assign_conds = []
        if user_ids:
            assign_conds.append(UserWarehouseAssignment.user_id.in_(user_ids))
        if warehouse_ids:
            assign_conds.append(UserWarehouseAssignment.warehouse_id.in_(warehouse_ids))
        if assign_conds:
            counts["user_warehouse_assignments"] = int(
                db.execute(delete(UserWarehouseAssignment).where(or_(*assign_conds))).rowcount or 0
            )
        else:
            counts["user_warehouse_assignments"] = 0

        # 3. Transfers (children -> parent)
        for model in (
            StockTransferReceiptLine,
            StockTransferDispatchLine,
            StockTransferReceipt,
            StockTransferDispatch,
            StockTransferHistory,
            StockTransferLine,
            StockTransfer,
            StockTransferSequence,
        ):
            counts[model.__tablename__] = int(
                db.execute(delete(model).where(model.company_id == deleted_company_id)).rowcount or 0
            )

        # 4. Sales Orders & Goods Issues (children -> parent)
        for model in (
            GoodsIssueLine,
            GoodsIssue,
            SalesOrderHistory,
            SalesOrderLine,
            SalesOrder,
            SalesOrderSequence,
        ):
            counts[model.__tablename__] = int(
                db.execute(delete(model).where(model.company_id == deleted_company_id)).rowcount or 0
            )

        # 5. Purchase Orders & Goods Receipts (children -> parent)
        for model in (
            GoodsReceiptLine,
            GoodsReceipt,
            PurchaseOrderHistory,
            PurchaseOrderLine,
            PurchaseOrder,
            PurchaseOrderSequence,
    ReportSchedule,
    ReportScheduleRun,
    PurchaseReturn,
    PurchaseReturnLine,
    SalesReturn,
    SalesReturnLine,
        ):
            counts[model.__tablename__] = int(
                db.execute(delete(model).where(model.company_id == deleted_company_id)).rowcount or 0
            )

        # 6. Inventory Adjustments (self-FK handled leaf-first)
        counts["report_schedule_runs"] = int(
            db.execute(delete(ReportScheduleRun).where(ReportScheduleRun.company_id == deleted_company_id)).rowcount or 0
        )
        counts["report_schedules"] = int(
            db.execute(delete(ReportSchedule).where(ReportSchedule.company_id == deleted_company_id)).rowcount or 0
        )
        counts["exchange_rates"] = int(
            db.execute(delete(ExchangeRate).where(ExchangeRate.company_id == deleted_company_id)).rowcount or 0
        )
        counts["bin_stock_allocations"] = int(
            db.execute(delete(BinStockAllocation).where(BinStockAllocation.company_id == deleted_company_id)).rowcount or 0
        )
        counts["warehouse_bins"] = int(
            db.execute(delete(WarehouseBin).where(WarehouseBin.company_id == deleted_company_id)).rowcount or 0
        )
        counts["warehouse_zones"] = int(
            db.execute(delete(WarehouseZone).where(WarehouseZone.company_id == deleted_company_id)).rowcount or 0
        )
        counts["inventory_serials"] = int(
            db.execute(delete(InventorySerial).where(InventorySerial.company_id == deleted_company_id)).rowcount or 0
        )
        counts["inventory_batches"] = int(
            db.execute(delete(InventoryBatch).where(InventoryBatch.company_id == deleted_company_id)).rowcount or 0
        )
        counts["notifications"] = int(
            db.execute(delete(Notification).where(Notification.company_id == deleted_company_id)).rowcount or 0
        )
        counts["inventory_valuation_movements"] = int(
            db.execute(delete(InventoryValuationMovement).where(InventoryValuationMovement.company_id == deleted_company_id)).rowcount or 0
        )
        counts["inventory_cost_balances"] = int(
            db.execute(delete(InventoryCostBalance).where(InventoryCostBalance.company_id == deleted_company_id)).rowcount or 0
        )
        counts["purchase_return_lines"] = int(
            db.execute(delete(PurchaseReturnLine).where(PurchaseReturnLine.company_id == deleted_company_id)).rowcount or 0
        )
        counts["purchase_returns"] = int(
            db.execute(delete(PurchaseReturn).where(PurchaseReturn.company_id == deleted_company_id)).rowcount or 0
        )
        counts["sales_return_lines"] = int(
            db.execute(delete(SalesReturnLine).where(SalesReturnLine.company_id == deleted_company_id)).rowcount or 0
        )
        counts["sales_returns"] = int(
            db.execute(delete(SalesReturn).where(SalesReturn.company_id == deleted_company_id)).rowcount or 0
        )
        counts["supplier_products"] = int(
            db.execute(
                delete(SupplierProduct).where(SupplierProduct.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["cycle_count_lines"] = int(
            db.execute(
                delete(CycleCountLine).where(CycleCountLine.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["cycle_count_sessions"] = int(
            db.execute(
                delete(CycleCountSession).where(CycleCountSession.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["document_reversals"] = int(
            db.execute(
                delete(DocumentReversal).where(DocumentReversal.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["stock_adjustment_requests"] = int(
            db.execute(
                delete(StockAdjustmentRequest).where(StockAdjustmentRequest.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["stock_adjustment_lines"] = int(
            db.execute(
                delete(StockAdjustmentLine).where(StockAdjustmentLine.company_id == deleted_company_id)
            ).rowcount
            or 0
        )
        counts["stock_adjustments"] = _delete_self_referential_by_company(
            db, StockAdjustment, StockAdjustment.reversal_of_adjustment_id, deleted_company_id
        )

        # 7. Immutable Stock Ledger (explicit transaction-local company-scoped DELETE guard)
        if _is_postgres(db):
            db.execute(text("SELECT set_config('stockpilot.allow_company_ledger_delete', 'true', true)"))
            db.execute(
                text("SELECT set_config('stockpilot.deleting_company_id', :cid, true)"),
                {"cid": str(deleted_company_id)},
            )
        counts["stock_ledger"] = _delete_self_referential_by_company(
            db, StockLedgerEntry, StockLedgerEntry.reversed_entry_id, deleted_company_id
        )

        # 8. Inventory Balances
        counts["inventory_balances"] = int(
            db.execute(
                delete(InventoryBalance).where(InventoryBalance.company_id == deleted_company_id)
            ).rowcount
            or 0
        )

        # 9. Master data (children -> parent)
        for model in (Product, Category, Supplier, Customer, UserInvitation, CompanySettings, Warehouse):
            counts[model.__tablename__] = int(
                db.execute(delete(model).where(model.company_id == deleted_company_id)).rowcount or 0
            )

        # 10. Non-Super Admin users belonging to this company
        counts["users"] = int(
            db.execute(
                delete(User).where(
                    User.company_id == deleted_company_id,
                    User.role != UserRole.SUPERADMIN.value,
                )
            ).rowcount
            or 0
        )

        # 11. Company record itself
        counts["companies"] = int(
            db.execute(delete(Company).where(Company.id == deleted_company_id)).rowcount or 0
        )

        # 12. Platform-level survival audit record (same atomic tx)
        audit = CompanyDeletionAudit(
            deleted_company_id=deleted_company_id,
            deleted_company_code=deleted_company_code,
            deleted_company_name=deleted_company_name,
            initiated_by_user_id=acting_user.id,
            initiated_by_email=acting_user.email,
            result="SUCCESS",
            deleted_counts=counts,
            error_summary=None,
            created_at=now,
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)
        return audit

    except CompanyDeletionValidationError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        orig = getattr(exc, "orig", None)
        diag = getattr(orig, "diag", None)
        sqlstate = getattr(orig, "sqlstate", None) or getattr(diag, "sqlstate", None)
        constraint_name = getattr(diag, "constraint_name", None)
        table_name = getattr(diag, "table_name", None)
        column_name = getattr(diag, "column_name", None)
        logger.exception(
            "Company deletion failed and was rolled back "
            "(company_id=%s, exc_type=%s, sqlstate=%s, constraint=%s, table=%s, column=%s)",
            deleted_company_id,
            type(exc).__name__,
            sqlstate,
            constraint_name,
            table_name,
            column_name,
        )
        try:
            fail_audit = CompanyDeletionAudit(
                deleted_company_id=deleted_company_id,
                deleted_company_code=deleted_company_code,
                deleted_company_name=deleted_company_name,
                initiated_by_user_id=acting_user.id,
                initiated_by_email=acting_user.email,
                result="FAILED",
                deleted_counts={},
                error_summary=(
                    f"Company deletion rolled back ({type(exc).__name__}"
                    + (f", sqlstate={sqlstate}" if sqlstate else "")
                    + (f", constraint={constraint_name}" if constraint_name else "")
                    + (f", table={table_name}" if table_name else "")
                    + ")."
                ),
                created_at=datetime.now(timezone.utc),
            )
            db.add(fail_audit)
            db.commit()
        except Exception as audit_exc:
            db.rollback()
            logger.exception(
                "Failed to record FAILED company deletion audit row (company_id=%s, exc_type=%s)",
                deleted_company_id,
                type(audit_exc).__name__,
            )
        raise CompanyDeletionError(
            "Unable to delete company due to dependent constraints. No data was modified."
        )
