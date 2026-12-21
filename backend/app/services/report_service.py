from collections import defaultdict
import csv
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import io
import math
import re
from typing import Iterable, Sequence
import uuid

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from app.models import (
    Category,
    Customer,
    GoodsIssue,
    GoodsIssueLine,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryBalance,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    SalesOrder,
    SalesOrderLine,
    StockLedgerEntry,
    StockTransfer,
    StockTransferDispatch,
    StockTransferDispatchLine,
    StockTransferLine,
    StockTransferReceipt,
    StockTransferReceiptLine,
    Supplier,
    User,
    Warehouse,
)
from app.schemas.inventory import PaginatedResponse, StockLedgerItemOut
from app.schemas.reports import (
    CategoryBreakdownOut,
    CurrencyTotalOut,
    CurrentStockItemOut,
    CustomerSalesReportItemOut,
    GoodsIssueReportItemOut,
    GoodsReceiptReportItemOut,
    InventorySummaryReportOut,
    LowStockItemOut,
    MovementSummaryGroupOut,
    OverviewReportOut,
    PaginatedReportOut,
    ProductPurchaseHistoryItemOut,
    ProductSalesReportItemOut,
    PurchaseOrderReportItemOut,
    PurchaseSummaryReportOut,
    SalesOrderReportItemOut,
    SalesSummaryReportOut,
    StockMovementItemOut,
    StockMovementReportOut,
    StockValuationReportOut,
    SupplierPurchaseReportItemOut,
    TimeSeriesPointOut,
    TopProductMetricOut,
    TransferHistoryReportItemOut,
    TransferInTransitReportItemOut,
    TransferOrderReportItemOut,
    TransferSummaryReportOut,
    WarehouseBreakdownOut,
)
from app.services.inventory_service import (
    InventoryError,
    _load_adjustment_labels,
    list_stock_ledger,
)

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")
ZERO4 = Decimal("0.0000")
ZERO2 = Decimal("0.00")
CSV_EXPORT_LIMIT = 10_000
MAX_DATE_RANGE_DAYS = 3660
_NUMERIC_RE = re.compile(r"^-?\d+(\.\d+)?$")


class ReportError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class ReportValidationError(ReportError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class ReportForbiddenError(ReportError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _q4(val: Decimal | int | float | None) -> Decimal:
    if val is None:
        return ZERO4
    return Decimal(val).quantize(Q4)


def _q2(val: Decimal | int | float | None) -> Decimal:
    if val is None:
        return ZERO2
    return Decimal(val).quantize(Q2)


def _fmt4(val: Decimal | int | float | None) -> str:
    return f"{_q4(val):.4f}"


def _fmt2(val: Decimal | int | float | None) -> str:
    return f"{_q2(val):.2f}"


def _fmt_price(val: Decimal | int | float | None) -> str:
    if val is None:
        return "0.00"
    return f"{Decimal(val).quantize(Decimal('0.000001')):.6f}".rstrip("0").rstrip(".") or "0"


def _stock_status(on_hand: Decimal, threshold: Decimal) -> str:
    if on_hand <= ZERO4:
        return "OUT_OF_STOCK"
    if threshold > ZERO4 and on_hand <= threshold:
        return "LOW_STOCK"
    return "IN_STOCK"


def _default_date_range(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    today = _utc_now().date()
    end = date_to or today
    start = date_from or date(end.year, end.month, 1)
    if start > end:
        raise ReportValidationError("date_from cannot be after date_to.")
    if (end - start).days > MAX_DATE_RANGE_DAYS:
        raise ReportValidationError(f"Date range cannot exceed {MAX_DATE_RANGE_DAYS} days.")
    return start, end


def _dt_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt_exclusive = datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return start_dt, end_dt_exclusive


def _resolve_warehouse_scope(
    requested_warehouse_id: uuid.UUID | None,
    allowed_warehouse_ids: list[uuid.UUID] | None,
) -> list[uuid.UUID] | None:
    if allowed_warehouse_ids is not None:
        allowed_set = set(allowed_warehouse_ids)
        if requested_warehouse_id is not None:
            if requested_warehouse_id not in allowed_set:
                raise ReportForbiddenError("You do not have access to the selected warehouse.")
            return [requested_warehouse_id]
        return list(allowed_warehouse_ids)
    if requested_warehouse_id is not None:
        return [requested_warehouse_id]
    return None


def _total_pages(total: int, page_size: int) -> int:
    return max(1, math.ceil(total / page_size)) if total > 0 else 1


def _to_date(val: date | datetime | str | None) -> date | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def _bucket_key(d: date, granularity: str) -> str:
    if granularity == "month":
        return f"{d.year:04d}-{d.month:02d}"
    if granularity == "week":
        iso_year, iso_week, _ = d.isocalendar()
        return f"{iso_year:04d}-W{iso_week:02d}"
    return d.isoformat()


def _auto_granularity(start: date, end: date) -> str:
    days = (end - start).days
    if days > 180:
        return "month"
    if days > 45:
        return "week"
    return "day"


def _currency_list(totals: dict[str, Decimal]) -> list[CurrencyTotalOut]:
    return [
        CurrencyTotalOut(currency_code=cur, amount=_fmt2(amt))
        for cur, amt in sorted(totals.items(), key=lambda kv: kv[0])
    ]


def _effective_unit_price(
    line_total: Decimal,
    ordered_qty: Decimal,
    fallback_unit_price: Decimal,
) -> Decimal:
    """Net unit value per ordered unit (including line discount and tax when available)."""
    if ordered_qty > ZERO4 and line_total >= ZERO2:
        return line_total / ordered_qty
    return fallback_unit_price


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection while preserving signed decimals."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    if _NUMERIC_RE.match(text):
        return text
    if text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def build_csv(
    *,
    report_title: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[object]],
    filter_context: dict[str, str] | None = None,
) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["Report", sanitize_csv_cell(report_title)])
    writer.writerow(["Generated At (UTC)", _utc_now().isoformat()])
    if filter_context:
        for k, v in filter_context.items():
            if v:
                writer.writerow([sanitize_csv_cell(k), sanitize_csv_cell(v)])
    writer.writerow([])
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    count = 0
    for row in rows:
        if count >= CSV_EXPORT_LIMIT:
            break
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
        count += 1
    return buf.getvalue()


def _warehouse_breakdown_query(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    wh_ids: list[uuid.UUID] | None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> list[WarehouseBreakdownOut]:
    if wh_ids is not None and not wh_ids:
        return []

    stmt = (
        select(
            Warehouse.id.label("warehouse_id"),
            Warehouse.code.label("warehouse_code"),
            Warehouse.name.label("warehouse_name"),
            func.count(func.distinct(InventoryBalance.product_id)).label("product_count"),
            func.coalesce(func.sum(InventoryBalance.on_hand_qty), 0).label("on_hand_qty"),
            func.coalesce(func.sum(InventoryBalance.reserved_qty), 0).label("reserved_qty"),
            func.coalesce(func.sum(InventoryBalance.incoming_qty), 0).label("incoming_qty"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                InventoryBalance.on_hand_qty > 0,
                                InventoryBalance.low_stock_threshold > 0,
                                InventoryBalance.on_hand_qty <= InventoryBalance.low_stock_threshold,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("low_stock_count"),
            func.coalesce(
                func.sum(
                    case((InventoryBalance.on_hand_qty <= 0, 1), else_=0)
                ),
                0,
            ).label("out_of_stock_count"),
        )
        .select_from(InventoryBalance)
        .join(Warehouse, Warehouse.id == InventoryBalance.warehouse_id)
        .join(Product, Product.id == InventoryBalance.product_id)
        .group_by(Warehouse.id, Warehouse.code, Warehouse.name)
        .order_by(Warehouse.name.asc())
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(wh_ids))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)

    rows = db.execute(stmt).all()
    results: list[WarehouseBreakdownOut] = []
    for r in rows:
        on_hand = _q4(r.on_hand_qty)
        reserved = _q4(r.reserved_qty)
        results.append(
            WarehouseBreakdownOut(
                warehouse_id=r.warehouse_id,
                warehouse_code=r.warehouse_code,
                warehouse_name=r.warehouse_name,
                product_count=int(r.product_count or 0),
                on_hand_qty=_fmt4(on_hand),
                reserved_qty=_fmt4(reserved),
                available_qty=_fmt4(on_hand - reserved),
                incoming_qty=_fmt4(r.incoming_qty),
                low_stock_count=int(r.low_stock_count or 0),
                out_of_stock_count=int(r.out_of_stock_count or 0),
            )
        )
    return results


def _category_breakdown_query(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    wh_ids: list[uuid.UUID] | None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> list[CategoryBreakdownOut]:
    if wh_ids is not None and not wh_ids:
        return []

    stmt = (
        select(
            Category.id.label("category_id"),
            Category.code.label("category_code"),
            Category.name.label("category_name"),
            func.count(func.distinct(InventoryBalance.product_id)).label("product_count"),
            func.coalesce(func.sum(InventoryBalance.on_hand_qty), 0).label("on_hand_qty"),
            func.coalesce(func.sum(InventoryBalance.reserved_qty), 0).label("reserved_qty"),
            func.coalesce(func.sum(InventoryBalance.incoming_qty), 0).label("incoming_qty"),
        )
        .select_from(InventoryBalance)
        .join(Product, Product.id == InventoryBalance.product_id)
        .join(Category, Category.id == Product.category_id)
        .group_by(Category.id, Category.code, Category.name)
        .order_by(Category.name.asc())
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(wh_ids))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)

    rows = db.execute(stmt).all()
    results: list[CategoryBreakdownOut] = []
    for r in rows:
        on_hand = _q4(r.on_hand_qty)
        reserved = _q4(r.reserved_qty)
        results.append(
            CategoryBreakdownOut(
                category_id=r.category_id,
                category_code=r.category_code,
                category_name=r.category_name,
                product_count=int(r.product_count or 0),
                on_hand_qty=_fmt4(on_hand),
                reserved_qty=_fmt4(reserved),
                available_qty=_fmt4(on_hand - reserved),
                incoming_qty=_fmt4(r.incoming_qty),
            )
        )
    return results


def _count_active_products(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> int:
    stmt = select(func.count(Product.id)).where(Product.is_active.is_(True))
    if company_id is not None:
        stmt = stmt.where(Product.company_id == company_id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(Product.id == product_id)
    return int(db.scalar(stmt) or 0)


def _count_warehouses(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    wh_ids: list[uuid.UUID] | None,
) -> int:
    if wh_ids is not None and not wh_ids:
        return 0
    stmt = select(func.count(Warehouse.id)).where(Warehouse.is_active.is_(True))
    if company_id is not None:
        stmt = stmt.where(Warehouse.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(Warehouse.id.in_(wh_ids))
    return int(db.scalar(stmt) or 0)


def _inventory_totals(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    wh_ids: list[uuid.UUID] | None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> tuple[Decimal, Decimal, Decimal, int, int]:
    if wh_ids is not None and not wh_ids:
        return ZERO4, ZERO4, ZERO4, 0, 0
    stmt = (
        select(
            func.coalesce(func.sum(InventoryBalance.on_hand_qty), 0),
            func.coalesce(func.sum(InventoryBalance.reserved_qty), 0),
            func.coalesce(func.sum(InventoryBalance.incoming_qty), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                InventoryBalance.on_hand_qty > 0,
                                InventoryBalance.low_stock_threshold > 0,
                                InventoryBalance.on_hand_qty <= InventoryBalance.low_stock_threshold,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(func.sum(case((InventoryBalance.on_hand_qty <= 0, 1), else_=0)), 0),
        )
        .select_from(InventoryBalance)
        .join(Product, Product.id == InventoryBalance.product_id)
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(wh_ids))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)

    row = db.execute(stmt).one()
    return _q4(row[0]), _q4(row[1]), _q4(row[2]), int(row[3] or 0), int(row[4] or 0)


VALUATION_UNAVAILABLE_EXPLANATION = (
    "Inventory valuation is currently unavailable because StockPilot AI does not yet store "
    "perpetual product cost, weighted-average cost, or FIFO cost layers across inventory balances "
    "and stock movements. Sales prices and raw Purchase Order prices are intentionally not used "
    "as inventory cost to avoid misleading financial figures."
)
VALUATION_REQUIRED_DATA = [
    "Per-SKU unit cost captured on opening stock and manual stock adjustments",
    "Landed unit cost or weighted-average / FIFO cost layers linked to Goods Receipts",
    "Consistent base company currency or verified FX conversion rates",
    "Cost carry-over rules for inter-warehouse stock transfers",
]


# ---------------------------------------------------------------------------
# 1. Inventory Reports
# ---------------------------------------------------------------------------


def get_inventory_summary_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> InventorySummaryReportOut:
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    on_hand, reserved, incoming, low_cnt, oos_cnt = _inventory_totals(
        db, company_id=company_id, wh_ids=wh_ids, category_id=category_id, product_id=product_id
    )
    return InventorySummaryReportOut(
        generated_at=_utc_now(),
        total_active_products=_count_active_products(
            db, company_id=company_id, category_id=category_id, product_id=product_id
        ),
        total_warehouses=_count_warehouses(db, company_id=company_id, wh_ids=wh_ids),
        total_on_hand_qty=_fmt4(on_hand),
        total_reserved_qty=_fmt4(reserved),
        total_available_qty=_fmt4(on_hand - reserved),
        total_incoming_qty=_fmt4(incoming),
        total_inventory_value=None,
        valuation_available=False,
        valuation_note=VALUATION_UNAVAILABLE_EXPLANATION,
        low_stock_count=low_cnt,
        out_of_stock_count=oos_cnt,
        warehouse_breakdown=_warehouse_breakdown_query(
            db, company_id=company_id, wh_ids=wh_ids, category_id=category_id, product_id=product_id
        ),
        category_breakdown=_category_breakdown_query(
            db, company_id=company_id, wh_ids=wh_ids, category_id=category_id, product_id=product_id
        ),
    )


def _current_stock_base_query(
    *,
    company_id: uuid.UUID | None,
    wh_ids: list[uuid.UUID] | None,
    category_id: uuid.UUID | None,
    product_id: uuid.UUID | None,
    stock_status: str | None,
    search: str | None,
):
    stmt = (
        select(
            InventoryBalance,
            Warehouse.code.label("warehouse_code"),
            Warehouse.name.label("warehouse_name"),
            Product.sku.label("sku"),
            Product.name.label("product_name"),
            Product.category_id.label("category_id"),
            Product.unit_of_measure.label("unit_of_measure"),
            Category.name.label("category_name"),
        )
        .select_from(InventoryBalance)
        .join(Warehouse, Warehouse.id == InventoryBalance.warehouse_id)
        .join(Product, Product.id == InventoryBalance.product_id)
        .join(Category, Category.id == Product.category_id)
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(wh_ids))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)
    if stock_status:
        st = stock_status.upper().strip()
        if st == "OUT_OF_STOCK":
            stmt = stmt.where(InventoryBalance.on_hand_qty <= 0)
        elif st == "LOW_STOCK":
            stmt = stmt.where(
                InventoryBalance.on_hand_qty > 0,
                InventoryBalance.low_stock_threshold > 0,
                InventoryBalance.on_hand_qty <= InventoryBalance.low_stock_threshold,
            )
        elif st == "IN_STOCK":
            stmt = stmt.where(
                InventoryBalance.on_hand_qty > 0,
                or_(
                    InventoryBalance.low_stock_threshold <= 0,
                    InventoryBalance.on_hand_qty > InventoryBalance.low_stock_threshold,
                ),
            )
        else:
            raise ReportValidationError(f"Unsupported stock_status filter: {stock_status}")
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.sku.ilike(like),
                Product.name.ilike(like),
                Warehouse.name.ilike(like),
                Warehouse.code.ilike(like),
            )
        )
    return stmt


def get_current_stock_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    stock_status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[CurrentStockItemOut]:
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, generated_at=now)

    base = _current_stock_base_query(
        company_id=company_id,
        wh_ids=wh_ids,
        category_id=category_id,
        product_id=product_id,
        stock_status=stock_status,
        search=search,
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    ordered = base.order_by(Warehouse.name.asc(), Product.sku.asc())
    if export_all:
        rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT)).all()
    else:
        rows = db.execute(ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[CurrentStockItemOut] = []
    for row in rows:
        bal: InventoryBalance = row[0]
        on_hand = _q4(bal.on_hand_qty)
        reserved = _q4(bal.reserved_qty)
        threshold = _q4(bal.low_stock_threshold)
        items.append(
            CurrentStockItemOut(
                warehouse_id=bal.warehouse_id,
                warehouse_code=row.warehouse_code,
                warehouse_name=row.warehouse_name,
                product_id=bal.product_id,
                sku=row.sku,
                product_name=row.product_name,
                category_id=row.category_id,
                category_name=row.category_name,
                unit_of_measure=row.unit_of_measure,
                on_hand_qty=_fmt4(on_hand),
                reserved_qty=_fmt4(reserved),
                available_qty=_fmt4(on_hand - reserved),
                incoming_qty=_fmt4(bal.incoming_qty),
                low_stock_threshold=_fmt4(threshold),
                stock_status=_stock_status(on_hand, threshold),  # type: ignore[arg-type]
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        generated_at=now,
    )


def get_low_stock_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    stock_status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[LowStockItemOut]:
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, generated_at=now)

    stmt = (
        select(
            InventoryBalance,
            Warehouse.code.label("warehouse_code"),
            Warehouse.name.label("warehouse_name"),
            Product.sku.label("sku"),
            Product.name.label("product_name"),
            Product.unit_of_measure.label("unit_of_measure"),
            Category.name.label("category_name"),
        )
        .select_from(InventoryBalance)
        .join(Warehouse, Warehouse.id == InventoryBalance.warehouse_id)
        .join(Product, Product.id == InventoryBalance.product_id)
        .join(Category, Category.id == Product.category_id)
        .where(
            or_(
                InventoryBalance.on_hand_qty <= 0,
                and_(
                    InventoryBalance.low_stock_threshold > 0,
                    InventoryBalance.on_hand_qty <= InventoryBalance.low_stock_threshold,
                ),
            )
        )
    )
    if company_id is not None:
        stmt = stmt.where(InventoryBalance.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(InventoryBalance.warehouse_id.in_(wh_ids))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if product_id is not None:
        stmt = stmt.where(InventoryBalance.product_id == product_id)
    if stock_status:
        st = stock_status.upper().strip()
        if st == "OUT_OF_STOCK":
            stmt = stmt.where(InventoryBalance.on_hand_qty <= 0)
        elif st == "LOW_STOCK":
            stmt = stmt.where(InventoryBalance.on_hand_qty > 0)
        else:
            raise ReportValidationError("Low stock report supports LOW_STOCK or OUT_OF_STOCK status.")
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.sku.ilike(like), Product.name.ilike(like), Warehouse.name.ilike(like)))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(InventoryBalance.on_hand_qty.asc(), Product.sku.asc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[LowStockItemOut] = []
    for row in rows:
        bal: InventoryBalance = row[0]
        on_hand = _q4(bal.on_hand_qty)
        reserved = _q4(bal.reserved_qty)
        threshold = _q4(bal.low_stock_threshold)
        incoming = _q4(bal.incoming_qty)
        suggested: str | None = None
        if threshold > ZERO4:
            gap = threshold - on_hand - incoming
            suggested = _fmt4(gap if gap > ZERO4 else ZERO4)
        items.append(
            LowStockItemOut(
                warehouse_id=bal.warehouse_id,
                warehouse_code=row.warehouse_code,
                warehouse_name=row.warehouse_name,
                product_id=bal.product_id,
                sku=row.sku,
                product_name=row.product_name,
                category_name=row.category_name,
                unit_of_measure=row.unit_of_measure,
                on_hand_qty=_fmt4(on_hand),
                reserved_qty=_fmt4(reserved),
                available_qty=_fmt4(on_hand - reserved),
                incoming_qty=_fmt4(incoming),
                low_stock_threshold=_fmt4(threshold),
                suggested_replenishment_qty=suggested,
                stock_status="OUT_OF_STOCK" if on_hand <= ZERO4 else "LOW_STOCK",
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        generated_at=now,
    )


def get_stock_movement_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    movement_type: str | None = None,
    group_by: str = "day",
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> StockMovementReportOut:
    start, end = _default_date_range(date_from, date_to)
    start_dt, end_dt = _dt_bounds(start, end)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    grp = group_by.lower().strip()
    if grp not in {"day", "week", "month", "product", "warehouse"}:
        raise ReportValidationError("group_by must be one of: day, week, month, product, warehouse.")
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return StockMovementReportOut(
            date_from=start,
            date_to=end,
            group_by=grp,  # type: ignore[arg-type]
            generated_at=now,
            opening_balance="0.0000",
            total_incoming_qty="0.0000",
            total_outgoing_qty="0.0000",
            closing_balance="0.0000",
            groups=[],
            items=[],
            total=0,
            page=page,
            page_size=page_size,
            total_pages=1,
        )

    def _apply_ledger_scope(stmt):
        stmt = stmt.join(Product, Product.id == StockLedgerEntry.product_id)
        if company_id is not None:
            stmt = stmt.where(StockLedgerEntry.company_id == company_id)
        if wh_ids is not None:
            stmt = stmt.where(StockLedgerEntry.warehouse_id.in_(wh_ids))
        if product_id is not None:
            stmt = stmt.where(StockLedgerEntry.product_id == product_id)
        if category_id is not None:
            stmt = stmt.where(Product.category_id == category_id)
        return stmt

    # Opening balance from ALL immutable movements strictly before start_dt
    # (never filtered by movement_type so opening/closing balances remain true!)
    opening_stmt = _apply_ledger_scope(
        select(func.coalesce(func.sum(StockLedgerEntry.quantity_delta), 0))
        .select_from(StockLedgerEntry)
        .where(StockLedgerEntry.transaction_date < start_dt)
    )
    opening_bal = _q4(db.scalar(opening_stmt))

    # Period totals
    period_stmt = _apply_ledger_scope(
        select(
            func.coalesce(
                func.sum(case((StockLedgerEntry.quantity_delta > 0, StockLedgerEntry.quantity_delta), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((StockLedgerEntry.quantity_delta < 0, -StockLedgerEntry.quantity_delta), else_=0)),
                0,
            ),
        )
        .select_from(StockLedgerEntry)
        .where(
            StockLedgerEntry.transaction_date >= start_dt,
            StockLedgerEntry.transaction_date < end_dt,
        )
    )
    if movement_type:
        period_stmt = period_stmt.where(StockLedgerEntry.movement_type == movement_type.upper().strip())
    p_row = db.execute(period_stmt).one()
    total_in = _q4(p_row[0])
    total_out = _q4(p_row[1])
    closing_bal = opening_bal + total_in - total_out

    # Grouped summary
    groups: list[MovementSummaryGroupOut] = []
    if grp in {"day", "week", "month"}:
        g_stmt = _apply_ledger_scope(
            select(
                StockLedgerEntry.transaction_date,
                StockLedgerEntry.quantity_delta,
            )
            .select_from(StockLedgerEntry)
            .where(
                StockLedgerEntry.transaction_date >= start_dt,
                StockLedgerEntry.transaction_date < end_dt,
            )
        )
        if movement_type:
            g_stmt = g_stmt.where(StockLedgerEntry.movement_type == movement_type.upper().strip())
        buckets: dict[str, dict[str, Decimal | int]] = defaultdict(
            lambda: {"in": ZERO4, "out": ZERO4, "count": 0}
        )
        for tx_dt, delta in db.execute(g_stmt).all():
            d = _to_date(tx_dt)
            if d is None:
                continue
            key = _bucket_key(d, grp)
            dv = _q4(delta)
            if dv > ZERO4:
                buckets[key]["in"] = Decimal(buckets[key]["in"]) + dv
            else:
                buckets[key]["out"] = Decimal(buckets[key]["out"]) + (-dv)
            buckets[key]["count"] = int(buckets[key]["count"]) + 1
        running = opening_bal
        for key in sorted(buckets.keys()):
            inc = _q4(buckets[key]["in"])  # type: ignore[arg-type]
            out = _q4(buckets[key]["out"])  # type: ignore[arg-type]
            net = inc - out
            groups.append(
                MovementSummaryGroupOut(
                    group_key=key,
                    label=key,
                    opening_balance=_fmt4(running),
                    total_incoming_qty=_fmt4(inc),
                    total_outgoing_qty=_fmt4(out),
                    net_change=_fmt4(net),
                    closing_balance=_fmt4(running + net),
                    entry_count=int(buckets[key]["count"]),
                )
            )
            running += net
    elif grp == "product":
        gp_stmt = _apply_ledger_scope(
            select(
                Product.id,
                Product.sku,
                Product.name,
                func.coalesce(func.sum(case((StockLedgerEntry.quantity_delta > 0, StockLedgerEntry.quantity_delta), else_=0)), 0),
                func.coalesce(func.sum(case((StockLedgerEntry.quantity_delta < 0, -StockLedgerEntry.quantity_delta), else_=0)), 0),
                func.count(StockLedgerEntry.id),
            )
            .select_from(StockLedgerEntry)
            .where(StockLedgerEntry.transaction_date >= start_dt, StockLedgerEntry.transaction_date < end_dt)
            .group_by(Product.id, Product.sku, Product.name)
            .order_by(Product.sku.asc())
        )
        if movement_type:
            gp_stmt = gp_stmt.where(StockLedgerEntry.movement_type == movement_type.upper().strip())
        for pid, sku, pname, inc_v, out_v, cnt in db.execute(gp_stmt).all():
            inc, out = _q4(inc_v), _q4(out_v)
            groups.append(
                MovementSummaryGroupOut(
                    group_key=str(pid),
                    label=f"{sku} — {pname}",
                    total_incoming_qty=_fmt4(inc),
                    total_outgoing_qty=_fmt4(out),
                    net_change=_fmt4(inc - out),
                    entry_count=int(cnt or 0),
                )
            )
    else:  # warehouse
        gw_stmt = _apply_ledger_scope(
            select(
                Warehouse.id,
                Warehouse.code,
                Warehouse.name,
                func.coalesce(func.sum(case((StockLedgerEntry.quantity_delta > 0, StockLedgerEntry.quantity_delta), else_=0)), 0),
                func.coalesce(func.sum(case((StockLedgerEntry.quantity_delta < 0, -StockLedgerEntry.quantity_delta), else_=0)), 0),
                func.count(StockLedgerEntry.id),
            )
            .select_from(StockLedgerEntry)
            .join(Warehouse, Warehouse.id == StockLedgerEntry.warehouse_id)
            .where(StockLedgerEntry.transaction_date >= start_dt, StockLedgerEntry.transaction_date < end_dt)
            .group_by(Warehouse.id, Warehouse.code, Warehouse.name)
            .order_by(Warehouse.name.asc())
        )
        if movement_type:
            gw_stmt = gw_stmt.where(StockLedgerEntry.movement_type == movement_type.upper().strip())
        for wid, wcode, wname, inc_v, out_v, cnt in db.execute(gw_stmt).all():
            inc, out = _q4(inc_v), _q4(out_v)
            groups.append(
                MovementSummaryGroupOut(
                    group_key=str(wid),
                    label=f"{wcode} — {wname}",
                    total_incoming_qty=_fmt4(inc),
                    total_outgoing_qty=_fmt4(out),
                    net_change=_fmt4(inc - out),
                    entry_count=int(cnt or 0),
                )
            )

    # Detailed rows
    detail_base = _apply_ledger_scope(
        select(
            StockLedgerEntry,
            Warehouse.code.label("warehouse_code"),
            Warehouse.name.label("warehouse_name"),
            Product.sku.label("sku"),
            Product.name.label("product_name"),
            Product.unit_of_measure.label("unit_of_measure"),
            User.full_name.label("performed_by_name"),
        )
        .select_from(StockLedgerEntry)
        .join(Warehouse, Warehouse.id == StockLedgerEntry.warehouse_id)
        .join(User, User.id == StockLedgerEntry.created_by_id)
        .where(
            StockLedgerEntry.transaction_date >= start_dt,
            StockLedgerEntry.transaction_date < end_dt,
        )
    )
    if movement_type:
        detail_base = detail_base.where(StockLedgerEntry.movement_type == movement_type.upper().strip())

    total = int(db.scalar(select(func.count()).select_from(detail_base.subquery())) or 0)
    ordered = detail_base.order_by(StockLedgerEntry.transaction_date.desc(), StockLedgerEntry.created_at.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    entries = [r[0] for r in rows]
    ref_ids = {e.reference_id for e in entries if e.reference_id is not None}
    labels = _load_adjustment_labels(db, ref_ids)
    items: list[StockMovementItemOut] = []
    for r in rows:
        e: StockLedgerEntry = r[0]
        ref_label = labels.get(e.reference_id) if e.reference_id else None
        items.append(
            StockMovementItemOut(
                id=e.id,
                transaction_date=e.transaction_date,
                movement_type=e.movement_type,
                reference_type=e.reference_type,
                reference_label=ref_label or e.reference_type,
                warehouse_id=e.warehouse_id,
                warehouse_code=r.warehouse_code,
                warehouse_name=r.warehouse_name,
                product_id=e.product_id,
                sku=r.sku,
                product_name=r.product_name,
                unit_of_measure=r.unit_of_measure,
                quantity_delta=_fmt4(e.quantity_delta),
                previous_on_hand=_fmt4(e.previous_on_hand),
                new_on_hand=_fmt4(e.new_on_hand),
                performed_by_name=r.performed_by_name,
            )
        )
    return StockMovementReportOut(
        date_from=start,
        date_to=end,
        group_by=grp,  # type: ignore[arg-type]
        generated_at=now,
        opening_balance=_fmt4(opening_bal),
        total_incoming_qty=_fmt4(total_in),
        total_outgoing_qty=_fmt4(total_out),
        closing_balance=_fmt4(closing_bal),
        groups=groups,
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
    )


def get_stock_ledger_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    movement_type: str | None = None,
    reference_type: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedResponse[StockLedgerItemOut]:
    _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    try:
        return list_stock_ledger(
            db,
            company_id=company_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            reference_type=reference_type,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            search=search,
            page=1 if export_all else page,
            page_size=min(CSV_EXPORT_LIMIT, 1000) if export_all else page_size,
            allowed_warehouse_ids=allowed_warehouse_ids,
        )
    except InventoryError as exc:
        raise ReportError(str(exc), status_code=exc.status_code) from exc


# ---------------------------------------------------------------------------
# 2. Purchase Reports
# ---------------------------------------------------------------------------


def _po_line_agg_subquery(company_id: uuid.UUID | None, product_id: uuid.UUID | None, category_id: uuid.UUID | None):
    stmt = select(
        PurchaseOrderLine.purchase_order_id.label("po_id"),
        func.coalesce(func.sum(PurchaseOrderLine.ordered_qty), 0).label("ordered_qty"),
        func.coalesce(func.sum(PurchaseOrderLine.received_accepted_qty), 0).label("accepted_qty"),
        func.coalesce(func.sum(PurchaseOrderLine.received_rejected_qty), 0).label("rejected_qty"),
        func.coalesce(
            func.sum(
                case(
                    (
                        PurchaseOrderLine.ordered_qty > 0,
                        PurchaseOrderLine.received_accepted_qty
                        * (PurchaseOrderLine.line_total / PurchaseOrderLine.ordered_qty),
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("accepted_value"),
    ).select_from(PurchaseOrderLine)
    if company_id is not None:
        stmt = stmt.where(PurchaseOrderLine.company_id == company_id)
    if product_id is not None or category_id is not None:
        stmt = stmt.join(Product, Product.id == PurchaseOrderLine.product_id)
        if product_id is not None:
            stmt = stmt.where(PurchaseOrderLine.product_id == product_id)
        if category_id is not None:
            stmt = stmt.where(Product.category_id == category_id)
    return stmt.group_by(PurchaseOrderLine.purchase_order_id).subquery()


def get_purchase_summary_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    status: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> PurchaseSummaryReportOut:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PurchaseSummaryReportOut(
            date_from=start,
            date_to=end,
            generated_at=now,
            total_purchase_orders=0,
            draft_orders=0,
            submitted_orders=0,
            approved_orders=0,
            partially_received_orders=0,
            fully_received_orders=0,
            cancelled_orders=0,
            ordered_values_by_currency=[],
            total_ordered_qty="0.0000",
            total_received_accepted_qty="0.0000",
            total_rejected_qty="0.0000",
            outstanding_qty="0.0000",
            accepted_receipt_values_by_currency=[],
            activity_over_time=[],
        )

    po_stmt = select(PurchaseOrder).where(
        PurchaseOrder.po_date >= start,
        PurchaseOrder.po_date <= end,
    )
    if company_id is not None:
        po_stmt = po_stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        po_stmt = po_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        po_stmt = po_stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        po_stmt = po_stmt.where(PurchaseOrder.status == status.upper().strip())

    # Status counts & ordered values by currency (no line join -> zero double-counting)
    st_stmt = select(
        PurchaseOrder.status,
        PurchaseOrder.currency_code,
        func.count(PurchaseOrder.id),
        func.coalesce(func.sum(PurchaseOrder.grand_total), 0),
    ).where(PurchaseOrder.po_date >= start, PurchaseOrder.po_date <= end)
    if company_id is not None:
        st_stmt = st_stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        st_stmt = st_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        st_stmt = st_stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        st_stmt = st_stmt.where(PurchaseOrder.status == status.upper().strip())
    st_stmt = st_stmt.group_by(PurchaseOrder.status, PurchaseOrder.currency_code)

    status_counts: dict[str, int] = defaultdict(int)
    ordered_by_cur: dict[str, Decimal] = defaultdict(lambda: ZERO2)
    total_pos = 0
    for st, cur, cnt, amt in db.execute(st_stmt).all():
        c = int(cnt or 0)
        status_counts[st] += c
        total_pos += c
        if st != "CANCELLED":
            ordered_by_cur[cur] += _q2(amt)

    # Line quantities & accepted receipt values (aggregated via subquery, never double-counted)
    line_agg = _po_line_agg_subquery(company_id, None, None)
    qty_stmt = (
        select(
            PurchaseOrder.currency_code,
            func.coalesce(func.sum(line_agg.c.ordered_qty), 0),
            func.coalesce(func.sum(line_agg.c.accepted_qty), 0),
            func.coalesce(func.sum(line_agg.c.rejected_qty), 0),
            func.coalesce(func.sum(line_agg.c.accepted_value), 0),
        )
        .select_from(PurchaseOrder)
        .join(line_agg, line_agg.c.po_id == PurchaseOrder.id)
        .where(
            PurchaseOrder.po_date >= start,
            PurchaseOrder.po_date <= end,
            PurchaseOrder.status != "CANCELLED",
        )
    )
    if company_id is not None:
        qty_stmt = qty_stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        qty_stmt = qty_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        qty_stmt = qty_stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        qty_stmt = qty_stmt.where(PurchaseOrder.status == status.upper().strip())
    qty_stmt = qty_stmt.group_by(PurchaseOrder.currency_code)

    total_ord_qty = ZERO4
    total_acc_qty = ZERO4
    total_rej_qty = ZERO4
    acc_val_by_cur: dict[str, Decimal] = defaultdict(lambda: ZERO2)
    for cur, ord_q, acc_q, rej_q, acc_v in db.execute(qty_stmt).all():
        total_ord_qty += _q4(ord_q)
        total_acc_qty += _q4(acc_q)
        total_rej_qty += _q4(rej_q)
        if _q2(acc_v) > ZERO2:
            acc_val_by_cur[cur] += _q2(acc_v)

    # Activity over time (non-cancelled PO count & ordered qty by bucket)
    gran = _auto_granularity(start, end)
    act_stmt = (
        select(
            PurchaseOrder.po_date,
            func.count(func.distinct(PurchaseOrder.id)),
            func.coalesce(func.sum(line_agg.c.ordered_qty), 0),
        )
        .select_from(PurchaseOrder)
        .outerjoin(line_agg, line_agg.c.po_id == PurchaseOrder.id)
        .where(
            PurchaseOrder.po_date >= start,
            PurchaseOrder.po_date <= end,
            PurchaseOrder.status != "CANCELLED",
        )
        .group_by(PurchaseOrder.po_date)
        .order_by(PurchaseOrder.po_date.asc())
    )
    if company_id is not None:
        act_stmt = act_stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        act_stmt = act_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        act_stmt = act_stmt.where(PurchaseOrder.supplier_id == supplier_id)

    buckets: dict[str, dict[str, Decimal | int]] = defaultdict(lambda: {"count": 0, "qty": ZERO4})
    for po_d, cnt, qty in db.execute(act_stmt).all():
        key = _bucket_key(po_d, gran)
        buckets[key]["count"] = int(buckets[key]["count"]) + int(cnt or 0)
        buckets[key]["qty"] = Decimal(buckets[key]["qty"]) + _q4(qty)

    activity = [
        TimeSeriesPointOut(period=k, order_count=int(v["count"]), quantity=_fmt4(v["qty"]))  # type: ignore[arg-type]
        for k, v in sorted(buckets.items())
    ]

    outstanding = max(ZERO4, total_ord_qty - total_acc_qty - total_rej_qty)
    return PurchaseSummaryReportOut(
        date_from=start,
        date_to=end,
        generated_at=now,
        total_purchase_orders=total_pos,
        draft_orders=status_counts["DRAFT"],
        submitted_orders=status_counts["SUBMITTED"],
        approved_orders=status_counts["APPROVED"],
        partially_received_orders=status_counts["PARTIALLY_RECEIVED"],
        fully_received_orders=status_counts["FULLY_RECEIVED"],
        cancelled_orders=status_counts["CANCELLED"],
        ordered_values_by_currency=_currency_list(ordered_by_cur),
        total_ordered_qty=_fmt4(total_ord_qty),
        total_received_accepted_qty=_fmt4(total_acc_qty),
        total_rejected_qty=_fmt4(total_rej_qty),
        outstanding_qty=_fmt4(outstanding),
        accepted_receipt_values_by_currency=_currency_list(acc_val_by_cur),
        activity_over_time=activity,
    )


def get_purchase_orders_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[PurchaseOrderReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    line_agg = _po_line_agg_subquery(company_id, None, None)
    stmt = (
        select(
            PurchaseOrder,
            Supplier.name.label("supplier_name"),
            Warehouse.name.label("warehouse_name"),
            func.coalesce(line_agg.c.ordered_qty, 0).label("ordered_qty"),
            func.coalesce(line_agg.c.accepted_qty, 0).label("accepted_qty"),
            func.coalesce(line_agg.c.rejected_qty, 0).label("rejected_qty"),
        )
        .select_from(PurchaseOrder)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(Warehouse, Warehouse.id == PurchaseOrder.warehouse_id)
        .outerjoin(line_agg, line_agg.c.po_id == PurchaseOrder.id)
        .where(PurchaseOrder.po_date >= start, PurchaseOrder.po_date <= end)
    )
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status.upper().strip())
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(PurchaseOrder.po_number.ilike(like), Supplier.name.ilike(like)))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(PurchaseOrder.po_date.desc(), PurchaseOrder.created_at.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[PurchaseOrderReportItemOut] = []
    for r in rows:
        po: PurchaseOrder = r[0]
        ord_q = _q4(r.ordered_qty)
        acc_q = _q4(r.accepted_qty)
        rej_q = _q4(r.rejected_qty)
        out_q = ZERO4 if po.status == "CANCELLED" else max(ZERO4, ord_q - acc_q - rej_q)
        items.append(
            PurchaseOrderReportItemOut(
                id=po.id,
                po_number=po.po_number,
                supplier_id=po.supplier_id,
                supplier_name=r.supplier_name,
                warehouse_id=po.warehouse_id,
                warehouse_name=r.warehouse_name,
                po_date=po.po_date,
                expected_delivery_date=po.expected_delivery_date,
                status=po.status,
                currency_code=po.currency_code,
                ordered_amount=_fmt2(po.grand_total),
                ordered_qty=_fmt4(ord_q),
                received_accepted_qty=_fmt4(acc_q),
                outstanding_qty=_fmt4(out_q),
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_supplier_purchases_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[SupplierPurchaseReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    line_agg = _po_line_agg_subquery(company_id, None, None)
    stmt = (
        select(
            Supplier.id.label("supplier_id"),
            Supplier.code.label("supplier_code"),
            Supplier.name.label("supplier_name"),
            PurchaseOrder.currency_code.label("currency_code"),
            func.count(func.distinct(PurchaseOrder.id)).label("po_count"),
            func.coalesce(func.sum(PurchaseOrder.grand_total), 0).label("ordered_value"),
            func.coalesce(func.sum(line_agg.c.accepted_value), 0).label("accepted_value"),
            func.coalesce(func.sum(line_agg.c.ordered_qty - line_agg.c.accepted_qty - line_agg.c.rejected_qty), 0).label("outstanding_qty"),
            func.max(PurchaseOrder.po_date).label("last_purchase_date"),
        )
        .select_from(PurchaseOrder)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .outerjoin(line_agg, line_agg.c.po_id == PurchaseOrder.id)
        .where(
            PurchaseOrder.po_date >= start,
            PurchaseOrder.po_date <= end,
            PurchaseOrder.status != "CANCELLED",
        )
        .group_by(Supplier.id, Supplier.code, Supplier.name, PurchaseOrder.currency_code)
    )
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(func.coalesce(func.sum(PurchaseOrder.grand_total), 0).desc(), Supplier.name.asc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items = [
        SupplierPurchaseReportItemOut(
            supplier_id=r.supplier_id,
            supplier_code=r.supplier_code,
            supplier_name=r.supplier_name,
            purchase_order_count=int(r.po_count or 0),
            currency_code=r.currency_code,
            total_ordered_value=_fmt2(r.ordered_value),
            total_accepted_received_value=_fmt2(r.accepted_value),
            outstanding_qty=_fmt4(max(ZERO4, _q4(r.outstanding_qty))),
            last_purchase_date=r.last_purchase_date,
        )
        for r in rows
    ]
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_product_purchases_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[ProductPurchaseHistoryItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    stmt = (
        select(
            PurchaseOrderLine,
            PurchaseOrder.po_number,
            PurchaseOrder.po_date,
            PurchaseOrder.currency_code,
            PurchaseOrder.status.label("po_status"),
            Supplier.id.label("supplier_id"),
            Supplier.name.label("supplier_name"),
            Warehouse.name.label("warehouse_name"),
            Product.sku,
            Product.name.label("product_name"),
        )
        .select_from(PurchaseOrderLine)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(Warehouse, Warehouse.id == PurchaseOrder.warehouse_id)
        .join(Product, Product.id == PurchaseOrderLine.product_id)
        .where(PurchaseOrder.po_date >= start, PurchaseOrder.po_date <= end)
    )
    if company_id is not None:
        stmt = stmt.where(PurchaseOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if product_id is not None:
        stmt = stmt.where(PurchaseOrderLine.product_id == product_id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status.upper().strip())

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(PurchaseOrder.po_date.desc(), PurchaseOrder.po_number.desc(), PurchaseOrderLine.line_number.asc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items = [
        ProductPurchaseHistoryItemOut(
            po_line_id=r[0].id,
            product_id=r[0].product_id,
            sku=r.sku,
            product_name=r.product_name,
            supplier_id=r.supplier_id,
            supplier_name=r.supplier_name,
            po_number=r.po_number,
            po_date=r.po_date,
            warehouse_name=r.warehouse_name,
            ordered_qty=_fmt4(r[0].ordered_qty),
            accepted_received_qty=_fmt4(r[0].received_accepted_qty),
            rejected_qty=_fmt4(r[0].received_rejected_qty),
            unit_purchase_price=_fmt_price(r[0].unit_price),
            currency_code=r.currency_code,
            receipt_status=r.po_status,
        )
        for r in rows
    ]
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_goods_receipts_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[GoodsReceiptReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    start_dt, end_dt = _dt_bounds(start, end)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    gr_line_agg = (
        select(
            GoodsReceiptLine.goods_receipt_id.label("gr_id"),
            func.coalesce(func.sum(GoodsReceiptLine.accepted_qty), 0).label("accepted_qty"),
            func.coalesce(func.sum(GoodsReceiptLine.rejected_qty), 0).label("rejected_qty"),
        )
        .group_by(GoodsReceiptLine.goods_receipt_id)
        .subquery()
    )
    stmt = (
        select(
            GoodsReceipt,
            PurchaseOrder.po_number,
            Supplier.name.label("supplier_name"),
            Warehouse.name.label("warehouse_name"),
            User.full_name.label("received_by_name"),
            func.coalesce(gr_line_agg.c.accepted_qty, 0).label("accepted_qty"),
            func.coalesce(gr_line_agg.c.rejected_qty, 0).label("rejected_qty"),
        )
        .select_from(GoodsReceipt)
        .join(PurchaseOrder, PurchaseOrder.id == GoodsReceipt.purchase_order_id)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(Warehouse, Warehouse.id == GoodsReceipt.warehouse_id)
        .join(User, User.id == GoodsReceipt.received_by_id)
        .outerjoin(gr_line_agg, gr_line_agg.c.gr_id == GoodsReceipt.id)
        .where(GoodsReceipt.receipt_date >= start_dt, GoodsReceipt.receipt_date < end_dt)
    )
    if company_id is not None:
        stmt = stmt.where(GoodsReceipt.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(GoodsReceipt.warehouse_id.in_(wh_ids))
    if supplier_id is not None:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(GoodsReceipt.receipt_date.desc(), GoodsReceipt.created_at.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items = [
        GoodsReceiptReportItemOut(
            id=r[0].id,
            receipt_number=r[0].receipt_number,
            po_number=r.po_number,
            supplier_name=r.supplier_name,
            warehouse_name=r.warehouse_name,
            receipt_date=r[0].receipt_date,
            accepted_qty=_fmt4(r.accepted_qty),
            rejected_qty=_fmt4(r.rejected_qty),
            received_by_name=r.received_by_name,
            status=r[0].status,
        )
        for r in rows
    ]
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


# ---------------------------------------------------------------------------
# 3. Sales Reports
# ---------------------------------------------------------------------------


def _so_line_agg_subquery(company_id: uuid.UUID | None, product_id: uuid.UUID | None, category_id: uuid.UUID | None):
    stmt = select(
        SalesOrderLine.sales_order_id.label("so_id"),
        func.coalesce(func.sum(SalesOrderLine.ordered_qty), 0).label("ordered_qty"),
        func.coalesce(func.sum(SalesOrderLine.fulfilled_qty), 0).label("fulfilled_qty"),
        func.coalesce(
            func.sum(
                case(
                    (
                        SalesOrderLine.ordered_qty > 0,
                        SalesOrderLine.fulfilled_qty
                        * (SalesOrderLine.line_total / SalesOrderLine.ordered_qty),
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("fulfilled_value"),
    ).select_from(SalesOrderLine)
    if company_id is not None:
        stmt = stmt.where(SalesOrderLine.company_id == company_id)
    if product_id is not None or category_id is not None:
        stmt = stmt.join(Product, Product.id == SalesOrderLine.product_id)
        if product_id is not None:
            stmt = stmt.where(SalesOrderLine.product_id == product_id)
        if category_id is not None:
            stmt = stmt.where(Product.category_id == category_id)
    return stmt.group_by(SalesOrderLine.sales_order_id).subquery()


def get_sales_summary_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    status: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> SalesSummaryReportOut:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return SalesSummaryReportOut(
            date_from=start,
            date_to=end,
            generated_at=now,
            total_sales_orders=0,
            draft_orders=0,
            submitted_orders=0,
            approved_orders=0,
            partially_fulfilled_orders=0,
            fully_fulfilled_orders=0,
            cancelled_orders=0,
            ordered_values_by_currency=[],
            fulfilled_values_by_currency=[],
            total_ordered_qty="0.0000",
            total_fulfilled_qty="0.0000",
            outstanding_fulfilment_qty="0.0000",
            activity_over_time=[],
        )

    st_stmt = select(
        SalesOrder.status,
        SalesOrder.currency_code,
        func.count(SalesOrder.id),
        func.coalesce(func.sum(SalesOrder.grand_total), 0),
    ).where(SalesOrder.order_date >= start, SalesOrder.order_date <= end)
    if company_id is not None:
        st_stmt = st_stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        st_stmt = st_stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        st_stmt = st_stmt.where(SalesOrder.customer_id == customer_id)
    if status:
        st_stmt = st_stmt.where(SalesOrder.status == status.upper().strip())
    st_stmt = st_stmt.group_by(SalesOrder.status, SalesOrder.currency_code)

    status_counts: dict[str, int] = defaultdict(int)
    ordered_by_cur: dict[str, Decimal] = defaultdict(lambda: ZERO2)
    total_sos = 0
    for st, cur, cnt, amt in db.execute(st_stmt).all():
        c = int(cnt or 0)
        status_counts[st] += c
        total_sos += c
        if st not in {"CANCELLED", "DRAFT"}:
            ordered_by_cur[cur] += _q2(amt)

    line_agg = _so_line_agg_subquery(company_id, None, None)
    qty_stmt = (
        select(
            SalesOrder.currency_code,
            func.coalesce(func.sum(line_agg.c.ordered_qty), 0),
            func.coalesce(func.sum(line_agg.c.fulfilled_qty), 0),
            func.coalesce(func.sum(line_agg.c.fulfilled_value), 0),
        )
        .select_from(SalesOrder)
        .join(line_agg, line_agg.c.so_id == SalesOrder.id)
        .where(
            SalesOrder.order_date >= start,
            SalesOrder.order_date <= end,
            SalesOrder.status.notin_(["CANCELLED", "DRAFT"]),
        )
    )
    if company_id is not None:
        qty_stmt = qty_stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        qty_stmt = qty_stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        qty_stmt = qty_stmt.where(SalesOrder.customer_id == customer_id)
    if status:
        qty_stmt = qty_stmt.where(SalesOrder.status == status.upper().strip())
    qty_stmt = qty_stmt.group_by(SalesOrder.currency_code)

    total_ord_qty = ZERO4
    total_ful_qty = ZERO4
    ful_val_by_cur: dict[str, Decimal] = defaultdict(lambda: ZERO2)
    for cur, ord_q, ful_q, ful_v in db.execute(qty_stmt).all():
        total_ord_qty += _q4(ord_q)
        total_ful_qty += _q4(ful_q)
        if _q2(ful_v) > ZERO2:
            ful_val_by_cur[cur] += _q2(ful_v)

    gran = _auto_granularity(start, end)
    act_stmt = (
        select(
            SalesOrder.order_date,
            func.count(func.distinct(SalesOrder.id)),
            func.coalesce(func.sum(line_agg.c.fulfilled_qty), 0),
        )
        .select_from(SalesOrder)
        .outerjoin(line_agg, line_agg.c.so_id == SalesOrder.id)
        .where(
            SalesOrder.order_date >= start,
            SalesOrder.order_date <= end,
            SalesOrder.status.notin_(["CANCELLED", "DRAFT"]),
        )
        .group_by(SalesOrder.order_date)
        .order_by(SalesOrder.order_date.asc())
    )
    if company_id is not None:
        act_stmt = act_stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        act_stmt = act_stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        act_stmt = act_stmt.where(SalesOrder.customer_id == customer_id)

    buckets: dict[str, dict[str, Decimal | int]] = defaultdict(lambda: {"count": 0, "qty": ZERO4})
    for so_d, cnt, qty in db.execute(act_stmt).all():
        key = _bucket_key(so_d, gran)
        buckets[key]["count"] = int(buckets[key]["count"]) + int(cnt or 0)
        buckets[key]["qty"] = Decimal(buckets[key]["qty"]) + _q4(qty)

    activity = [
        TimeSeriesPointOut(period=k, order_count=int(v["count"]), quantity=_fmt4(v["qty"]))  # type: ignore[arg-type]
        for k, v in sorted(buckets.items())
    ]

    return SalesSummaryReportOut(
        date_from=start,
        date_to=end,
        generated_at=now,
        total_sales_orders=total_sos,
        draft_orders=status_counts["DRAFT"],
        submitted_orders=status_counts["SUBMITTED"],
        approved_orders=status_counts["APPROVED"],
        partially_fulfilled_orders=status_counts["PARTIALLY_FULFILLED"],
        fully_fulfilled_orders=status_counts["FULLY_FULFILLED"],
        cancelled_orders=status_counts["CANCELLED"],
        ordered_values_by_currency=_currency_list(ordered_by_cur),
        fulfilled_values_by_currency=_currency_list(ful_val_by_cur),
        total_ordered_qty=_fmt4(total_ord_qty),
        total_fulfilled_qty=_fmt4(total_ful_qty),
        outstanding_fulfilment_qty=_fmt4(max(ZERO4, total_ord_qty - total_ful_qty)),
        activity_over_time=activity,
    )


def get_sales_orders_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[SalesOrderReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    line_agg = _so_line_agg_subquery(company_id, None, None)
    stmt = (
        select(
            SalesOrder,
            Customer.name.label("customer_name"),
            Warehouse.name.label("warehouse_name"),
            func.coalesce(line_agg.c.ordered_qty, 0).label("ordered_qty"),
            func.coalesce(line_agg.c.fulfilled_qty, 0).label("fulfilled_qty"),
        )
        .select_from(SalesOrder)
        .join(Customer, Customer.id == SalesOrder.customer_id)
        .join(Warehouse, Warehouse.id == SalesOrder.warehouse_id)
        .outerjoin(line_agg, line_agg.c.so_id == SalesOrder.id)
        .where(SalesOrder.order_date >= start, SalesOrder.order_date <= end)
    )
    if company_id is not None:
        stmt = stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)
    if status:
        stmt = stmt.where(SalesOrder.status == status.upper().strip())
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(SalesOrder.so_number.ilike(like), Customer.name.ilike(like)))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(SalesOrder.order_date.desc(), SalesOrder.created_at.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[SalesOrderReportItemOut] = []
    for r in rows:
        so: SalesOrder = r[0]
        ord_q = _q4(r.ordered_qty)
        ful_q = _q4(r.fulfilled_qty)
        out_q = ZERO4 if so.status == "CANCELLED" else max(ZERO4, ord_q - ful_q)
        items.append(
            SalesOrderReportItemOut(
                id=so.id,
                so_number=so.so_number,
                customer_id=so.customer_id,
                customer_name=r.customer_name,
                warehouse_id=so.warehouse_id,
                warehouse_name=r.warehouse_name,
                order_date=so.order_date,
                requested_delivery_date=so.requested_delivery_date,
                status=so.status,
                currency_code=so.currency_code,
                ordered_amount=_fmt2(so.grand_total),
                ordered_qty=_fmt4(ord_q),
                fulfilled_qty=_fmt4(ful_q),
                outstanding_qty=_fmt4(out_q),
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_customer_sales_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[CustomerSalesReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    line_agg = _so_line_agg_subquery(company_id, None, None)
    stmt = (
        select(
            Customer.id.label("customer_id"),
            Customer.code.label("customer_code"),
            Customer.name.label("customer_name"),
            SalesOrder.currency_code.label("currency_code"),
            func.count(func.distinct(SalesOrder.id)).label("so_count"),
            func.coalesce(func.sum(SalesOrder.grand_total), 0).label("ordered_value"),
            func.coalesce(func.sum(line_agg.c.fulfilled_value), 0).label("fulfilled_value"),
            func.max(SalesOrder.order_date).label("last_order_date"),
        )
        .select_from(SalesOrder)
        .join(Customer, Customer.id == SalesOrder.customer_id)
        .outerjoin(line_agg, line_agg.c.so_id == SalesOrder.id)
        .where(
            SalesOrder.order_date >= start,
            SalesOrder.order_date <= end,
            SalesOrder.status.notin_(["CANCELLED", "DRAFT"]),
        )
        .group_by(Customer.id, Customer.code, Customer.name, SalesOrder.currency_code)
    )
    if company_id is not None:
        stmt = stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(func.coalesce(func.sum(line_agg.c.fulfilled_value), 0).desc(), Customer.name.asc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items = [
        CustomerSalesReportItemOut(
            customer_id=r.customer_id,
            customer_code=r.customer_code,
            customer_name=r.customer_name,
            sales_order_count=int(r.so_count or 0),
            currency_code=r.currency_code,
            total_ordered_value=_fmt2(r.ordered_value),
            total_fulfilled_value=_fmt2(r.fulfilled_value),
            last_order_date=r.last_order_date,
        )
        for r in rows
    ]
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_product_sales_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[ProductSalesReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    stmt = (
        select(
            Product.id.label("product_id"),
            Product.sku,
            Product.name.label("product_name"),
            Product.unit_of_measure,
            SalesOrder.currency_code,
            func.coalesce(func.sum(SalesOrderLine.ordered_qty), 0).label("ordered_qty"),
            func.coalesce(func.sum(SalesOrderLine.fulfilled_qty), 0).label("fulfilled_qty"),
            func.coalesce(func.sum(SalesOrderLine.line_total), 0).label("ordered_val"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            SalesOrderLine.ordered_qty > 0,
                            SalesOrderLine.fulfilled_qty
                            * (SalesOrderLine.line_total / SalesOrderLine.ordered_qty),
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("fulfilled_val"),
        )
        .select_from(SalesOrderLine)
        .join(SalesOrder, SalesOrder.id == SalesOrderLine.sales_order_id)
        .join(Product, Product.id == SalesOrderLine.product_id)
        .where(
            SalesOrder.order_date >= start,
            SalesOrder.order_date <= end,
            SalesOrder.status.notin_(["CANCELLED", "DRAFT"]),
        )
        .group_by(Product.id, Product.sku, Product.name, Product.unit_of_measure, SalesOrder.currency_code)
    )
    if company_id is not None:
        stmt = stmt.where(SalesOrder.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)
    if product_id is not None:
        stmt = stmt.where(SalesOrderLine.product_id == product_id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(func.coalesce(func.sum(SalesOrderLine.fulfilled_qty), 0).desc(), Product.sku.asc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[ProductSalesReportItemOut] = []
    for r in rows:
        ord_q = _q4(r.ordered_qty)
        ful_q = _q4(r.fulfilled_qty)
        ord_v = _q2(r.ordered_val)
        ful_v = _q2(r.fulfilled_val)
        avg_price = _fmt_price(ord_v / ord_q) if ord_q > ZERO4 else None
        items.append(
            ProductSalesReportItemOut(
                product_id=r.product_id,
                sku=r.sku,
                product_name=r.product_name,
                unit_of_measure=r.unit_of_measure,
                currency_code=r.currency_code,
                quantity_ordered=_fmt4(ord_q),
                quantity_fulfilled=_fmt4(ful_q),
                outstanding_qty=_fmt4(max(ZERO4, ord_q - ful_q)),
                ordered_sales_value=_fmt2(ord_v),
                fulfilled_sales_value=_fmt2(ful_v),
                average_selling_price=avg_price,
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_goods_issues_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[GoodsIssueReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    start_dt, end_dt = _dt_bounds(start, end)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    stmt = (
        select(
            GoodsIssueLine,
            GoodsIssue.id.label("gi_id"),
            GoodsIssue.issue_number,
            GoodsIssue.issue_date,
            SalesOrder.so_number,
            Customer.name.label("customer_name"),
            Warehouse.name.label("warehouse_name"),
            Product.sku,
            Product.name.label("product_name"),
            User.full_name.label("issued_by_name"),
        )
        .select_from(GoodsIssueLine)
        .join(GoodsIssue, GoodsIssue.id == GoodsIssueLine.goods_issue_id)
        .join(SalesOrder, SalesOrder.id == GoodsIssue.sales_order_id)
        .join(Customer, Customer.id == SalesOrder.customer_id)
        .join(Warehouse, Warehouse.id == GoodsIssue.warehouse_id)
        .join(Product, Product.id == GoodsIssueLine.product_id)
        .join(User, User.id == GoodsIssue.issued_by_id)
        .where(GoodsIssue.issue_date >= start_dt, GoodsIssue.issue_date < end_dt)
    )
    if company_id is not None:
        stmt = stmt.where(GoodsIssue.company_id == company_id)
    if wh_ids is not None:
        stmt = stmt.where(GoodsIssue.warehouse_id.in_(wh_ids))
    if customer_id is not None:
        stmt = stmt.where(SalesOrder.customer_id == customer_id)
    if product_id is not None:
        stmt = stmt.where(GoodsIssueLine.product_id == product_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(GoodsIssue.issue_date.desc(), GoodsIssue.issue_number.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items = [
        GoodsIssueReportItemOut(
            id=r.gi_id,
            gi_line_id=r[0].id,
            issue_number=r.issue_number,
            so_number=r.so_number,
            customer_name=r.customer_name,
            warehouse_name=r.warehouse_name,
            issue_date=r.issue_date,
            product_id=r[0].product_id,
            sku=r.sku,
            product_name=r.product_name,
            issued_qty=_fmt4(r[0].issued_qty),
            issued_by_name=r.issued_by_name,
        )
        for r in rows
    ]
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


# ---------------------------------------------------------------------------
# 4. Stock Transfer Reports
# ---------------------------------------------------------------------------


def _tr_line_agg_subquery(company_id: uuid.UUID | None, product_id: uuid.UUID | None = None):
    stmt = select(
        StockTransferLine.transfer_id.label("transfer_id"),
        func.count(func.distinct(StockTransferLine.product_id)).label("product_count"),
        func.coalesce(func.sum(StockTransferLine.dispatched_qty), 0).label("dispatched_qty"),
        func.coalesce(func.sum(StockTransferLine.received_accepted_qty), 0).label("accepted_qty"),
        func.coalesce(func.sum(StockTransferLine.received_rejected_qty), 0).label("rejected_qty"),
    ).select_from(StockTransferLine)
    if company_id is not None:
        stmt = stmt.where(StockTransferLine.company_id == company_id)
    if product_id is not None:
        stmt = stmt.where(StockTransferLine.product_id == product_id)
    return stmt.group_by(StockTransferLine.transfer_id).subquery()


def _apply_transfer_wh_scope(stmt, wh_ids: list[uuid.UUID] | None):
    if wh_ids is not None:
        stmt = stmt.where(
            or_(
                StockTransfer.source_warehouse_id.in_(wh_ids),
                StockTransfer.destination_warehouse_id.in_(wh_ids),
            )
        )
    return stmt


def get_transfer_summary_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    status: str | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> TransferSummaryReportOut:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return TransferSummaryReportOut(
            date_from=start,
            date_to=end,
            generated_at=now,
            total_transfers=0,
            draft_transfers=0,
            submitted_transfers=0,
            approved_transfers=0,
            partially_received_transfers=0,
            fully_received_transfers=0,
            cancelled_transfers=0,
            total_dispatched_qty="0.0000",
            total_accepted_received_qty="0.0000",
            total_rejected_qty="0.0000",
            outstanding_in_transit_qty="0.0000",
            activity_over_time=[],
        )

    st_stmt = _apply_transfer_wh_scope(
        select(StockTransfer.status, func.count(StockTransfer.id))
        .where(StockTransfer.transfer_date >= start, StockTransfer.transfer_date <= end),
        wh_ids,
    )
    if company_id is not None:
        st_stmt = st_stmt.where(StockTransfer.company_id == company_id)
    if status:
        st_stmt = st_stmt.where(StockTransfer.status == status.upper().strip())
    st_stmt = st_stmt.group_by(StockTransfer.status)

    counts: dict[str, int] = defaultdict(int)
    total_tr = 0
    for st, cnt in db.execute(st_stmt).all():
        c = int(cnt or 0)
        counts[st] += c
        total_tr += c

    line_agg = _tr_line_agg_subquery(company_id)
    qty_stmt = _apply_transfer_wh_scope(
        select(
            func.coalesce(func.sum(line_agg.c.dispatched_qty), 0),
            func.coalesce(func.sum(line_agg.c.accepted_qty), 0),
            func.coalesce(func.sum(line_agg.c.rejected_qty), 0),
        )
        .select_from(StockTransfer)
        .join(line_agg, line_agg.c.transfer_id == StockTransfer.id)
        .where(StockTransfer.transfer_date >= start, StockTransfer.transfer_date <= end),
        wh_ids,
    )
    if company_id is not None:
        qty_stmt = qty_stmt.where(StockTransfer.company_id == company_id)
    if status:
        qty_stmt = qty_stmt.where(StockTransfer.status == status.upper().strip())
    d_q, a_q, r_q = db.execute(qty_stmt).one()
    dispatched, accepted, rejected = _q4(d_q), _q4(a_q), _q4(r_q)
    in_transit = max(ZERO4, dispatched - accepted - rejected)

    gran = _auto_granularity(start, end)
    act_stmt = _apply_transfer_wh_scope(
        select(
            StockTransfer.transfer_date,
            func.count(func.distinct(StockTransfer.id)),
            func.coalesce(func.sum(line_agg.c.dispatched_qty), 0),
        )
        .select_from(StockTransfer)
        .outerjoin(line_agg, line_agg.c.transfer_id == StockTransfer.id)
        .where(
            StockTransfer.transfer_date >= start,
            StockTransfer.transfer_date <= end,
            StockTransfer.status != "CANCELLED",
        )
        .group_by(StockTransfer.transfer_date)
        .order_by(StockTransfer.transfer_date.asc()),
        wh_ids,
    )
    if company_id is not None:
        act_stmt = act_stmt.where(StockTransfer.company_id == company_id)

    buckets: dict[str, dict[str, Decimal | int]] = defaultdict(lambda: {"count": 0, "qty": ZERO4})
    for tr_d, cnt, qty in db.execute(act_stmt).all():
        key = _bucket_key(tr_d, gran)
        buckets[key]["count"] = int(buckets[key]["count"]) + int(cnt or 0)
        buckets[key]["qty"] = Decimal(buckets[key]["qty"]) + _q4(qty)

    activity = [
        TimeSeriesPointOut(period=k, order_count=int(v["count"]), quantity=_fmt4(v["qty"]))  # type: ignore[arg-type]
        for k, v in sorted(buckets.items())
    ]

    return TransferSummaryReportOut(
        date_from=start,
        date_to=end,
        generated_at=now,
        total_transfers=total_tr,
        draft_transfers=counts["DRAFT"],
        submitted_transfers=counts["SUBMITTED"],
        approved_transfers=counts["APPROVED"],
        partially_received_transfers=counts["PARTIALLY_RECEIVED"],
        fully_received_transfers=counts["FULLY_RECEIVED"],
        cancelled_transfers=counts["CANCELLED"],
        total_dispatched_qty=_fmt4(dispatched),
        total_accepted_received_qty=_fmt4(accepted),
        total_rejected_qty=_fmt4(rejected),
        outstanding_in_transit_qty=_fmt4(in_transit),
        activity_over_time=activity,
    )


def get_transfer_orders_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[TransferOrderReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    src_wh = aliased(Warehouse)
    dst_wh = aliased(Warehouse)
    line_agg = _tr_line_agg_subquery(company_id)
    stmt = _apply_transfer_wh_scope(
        select(
            StockTransfer,
            src_wh.name.label("src_name"),
            dst_wh.name.label("dst_name"),
            func.coalesce(line_agg.c.product_count, 0).label("product_count"),
            func.coalesce(line_agg.c.dispatched_qty, 0).label("dispatched_qty"),
            func.coalesce(line_agg.c.accepted_qty, 0).label("accepted_qty"),
            func.coalesce(line_agg.c.rejected_qty, 0).label("rejected_qty"),
        )
        .select_from(StockTransfer)
        .join(src_wh, src_wh.id == StockTransfer.source_warehouse_id)
        .join(dst_wh, dst_wh.id == StockTransfer.destination_warehouse_id)
        .outerjoin(line_agg, line_agg.c.transfer_id == StockTransfer.id)
        .where(StockTransfer.transfer_date >= start, StockTransfer.transfer_date <= end),
        wh_ids,
    )
    if company_id is not None:
        stmt = stmt.where(StockTransfer.company_id == company_id)
    if status:
        stmt = stmt.where(StockTransfer.status == status.upper().strip())
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                StockTransfer.transfer_number.ilike(like),
                src_wh.name.ilike(like),
                dst_wh.name.ilike(like),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(StockTransfer.transfer_date.desc(), StockTransfer.created_at.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[TransferOrderReportItemOut] = []
    for r in rows:
        tr: StockTransfer = r[0]
        disp, acc, rej = _q4(r.dispatched_qty), _q4(r.accepted_qty), _q4(r.rejected_qty)
        items.append(
            TransferOrderReportItemOut(
                id=tr.id,
                transfer_number=tr.transfer_number,
                source_warehouse_id=tr.source_warehouse_id,
                source_warehouse_name=r.src_name,
                destination_warehouse_id=tr.destination_warehouse_id,
                destination_warehouse_name=r.dst_name,
                transfer_date=tr.transfer_date,
                expected_arrival_date=tr.expected_arrival_date,
                status=tr.status,
                product_count=int(r.product_count or 0),
                dispatched_qty=_fmt4(disp),
                received_accepted_qty=_fmt4(acc),
                rejected_qty=_fmt4(rej),
                outstanding_qty=_fmt4(max(ZERO4, disp - acc - rej)),
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


def get_transfer_in_transit_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[TransferInTransitReportItemOut]:
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, generated_at=now)

    src_wh = aliased(Warehouse)
    dst_wh = aliased(Warehouse)
    in_transit_expr = (
        StockTransferLine.dispatched_qty
        - StockTransferLine.received_accepted_qty
        - StockTransferLine.received_rejected_qty
    )
    stmt = _apply_transfer_wh_scope(
        select(
            StockTransfer.id.label("transfer_id"),
            StockTransfer.transfer_number,
            StockTransfer.dispatched_at,
            StockTransfer.expected_arrival_date,
            src_wh.name.label("src_name"),
            dst_wh.name.label("dst_name"),
            Product.id.label("product_id"),
            Product.sku,
            Product.name.label("product_name"),
            Product.unit_of_measure,
            StockTransferLine.dispatched_qty,
            StockTransferLine.received_accepted_qty,
            StockTransferLine.received_rejected_qty,
        )
        .select_from(StockTransferLine)
        .join(StockTransfer, StockTransfer.id == StockTransferLine.transfer_id)
        .join(src_wh, src_wh.id == StockTransfer.source_warehouse_id)
        .join(dst_wh, dst_wh.id == StockTransfer.destination_warehouse_id)
        .join(Product, Product.id == StockTransferLine.product_id)
        .where(in_transit_expr > 0),
        wh_ids,
    )
    if company_id is not None:
        stmt = stmt.where(StockTransfer.company_id == company_id)
    if product_id is not None:
        stmt = stmt.where(StockTransferLine.product_id == product_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    ordered = stmt.order_by(StockTransfer.dispatched_at.desc(), StockTransfer.transfer_number.desc())
    rows = db.execute(ordered.limit(CSV_EXPORT_LIMIT) if export_all else ordered.offset((page - 1) * page_size).limit(page_size)).all()

    items: list[TransferInTransitReportItemOut] = []
    for r in rows:
        disp, acc, rej = _q4(r.dispatched_qty), _q4(r.received_accepted_qty), _q4(r.received_rejected_qty)
        items.append(
            TransferInTransitReportItemOut(
                transfer_id=r.transfer_id,
                transfer_number=r.transfer_number,
                source_warehouse_name=r.src_name,
                destination_warehouse_name=r.dst_name,
                product_id=r.product_id,
                sku=r.sku,
                product_name=r.product_name,
                unit_of_measure=r.unit_of_measure,
                dispatched_qty=_fmt4(disp),
                accepted_received_qty=_fmt4(acc),
                rejected_qty=_fmt4(rej),
                remaining_in_transit_qty=_fmt4(max(ZERO4, disp - acc - rej)),
                dispatch_date=r.dispatched_at,
                expected_arrival_date=r.expected_arrival_date,
            )
        )
    return PaginatedReportOut(
        items=items,
        total=total,
        page=1 if export_all else page,
        page_size=len(items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        generated_at=now,
    )


def get_transfer_history_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 25,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
    export_all: bool = False,
) -> PaginatedReportOut[TransferHistoryReportItemOut]:
    start, end = _default_date_range(date_from, date_to)
    start_dt, end_dt = _dt_bounds(start, end)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()
    if wh_ids is not None and not wh_ids:
        return PaginatedReportOut(items=[], total=0, page=page, page_size=page_size, total_pages=1, date_from=start, date_to=end, generated_at=now)

    src_wh = aliased(Warehouse)
    dst_wh = aliased(Warehouse)
    d_line_agg = (
        select(
            StockTransferDispatchLine.dispatch_id.label("d_id"),
            func.coalesce(func.sum(StockTransferDispatchLine.dispatched_qty), 0).label("qty"),
        )
        .group_by(StockTransferDispatchLine.dispatch_id)
        .subquery()
    )
    d_stmt = _apply_transfer_wh_scope(
        select(
            StockTransferDispatch,
            StockTransfer.transfer_number,
            src_wh.name.label("src_name"),
            dst_wh.name.label("dst_name"),
            User.full_name.label("actor_name"),
            func.coalesce(d_line_agg.c.qty, 0).label("total_qty"),
        )
        .select_from(StockTransferDispatch)
        .join(StockTransfer, StockTransfer.id == StockTransferDispatch.transfer_id)
        .join(src_wh, src_wh.id == StockTransfer.source_warehouse_id)
        .join(dst_wh, dst_wh.id == StockTransfer.destination_warehouse_id)
        .join(User, User.id == StockTransferDispatch.dispatched_by_id)
        .outerjoin(d_line_agg, d_line_agg.c.d_id == StockTransferDispatch.id)
        .where(StockTransferDispatch.dispatch_date >= start_dt, StockTransferDispatch.dispatch_date < end_dt),
        wh_ids,
    )
    if company_id is not None:
        d_stmt = d_stmt.where(StockTransferDispatch.company_id == company_id)

    r_line_agg = (
        select(
            StockTransferReceiptLine.receipt_id.label("r_id"),
            func.coalesce(func.sum(StockTransferReceiptLine.accepted_qty), 0).label("acc_qty"),
            func.coalesce(func.sum(StockTransferReceiptLine.rejected_qty), 0).label("rej_qty"),
        )
        .group_by(StockTransferReceiptLine.receipt_id)
        .subquery()
    )
    r_stmt = _apply_transfer_wh_scope(
        select(
            StockTransferReceipt,
            StockTransfer.transfer_number,
            src_wh.name.label("src_name"),
            dst_wh.name.label("dst_name"),
            User.full_name.label("actor_name"),
            func.coalesce(r_line_agg.c.acc_qty, 0).label("acc_qty"),
            func.coalesce(r_line_agg.c.rej_qty, 0).label("rej_qty"),
        )
        .select_from(StockTransferReceipt)
        .join(StockTransfer, StockTransfer.id == StockTransferReceipt.transfer_id)
        .join(src_wh, src_wh.id == StockTransfer.source_warehouse_id)
        .join(dst_wh, dst_wh.id == StockTransfer.destination_warehouse_id)
        .join(User, User.id == StockTransferReceipt.received_by_id)
        .outerjoin(r_line_agg, r_line_agg.c.r_id == StockTransferReceipt.id)
        .where(StockTransferReceipt.receipt_date >= start_dt, StockTransferReceipt.receipt_date < end_dt),
        wh_ids,
    )
    if company_id is not None:
        r_stmt = r_stmt.where(StockTransferReceipt.company_id == company_id)

    events: list[TransferHistoryReportItemOut] = []
    for row in db.execute(d_stmt.limit(CSV_EXPORT_LIMIT)).all():
        d_obj: StockTransferDispatch = row[0]
        events.append(
            TransferHistoryReportItemOut(
                event_id=d_obj.id,
                event_type="DISPATCH",
                document_number=d_obj.dispatch_number,
                transfer_number=row.transfer_number,
                source_warehouse_name=row.src_name,
                destination_warehouse_name=row.dst_name,
                event_date=d_obj.dispatch_date,
                total_qty=_fmt4(row.total_qty),
                actor_name=row.actor_name,
                notes=d_obj.notes,
            )
        )
    for row in db.execute(r_stmt.limit(CSV_EXPORT_LIMIT)).all():
        r_obj: StockTransferReceipt = row[0]
        acc, rej = _q4(row.acc_qty), _q4(row.rej_qty)
        events.append(
            TransferHistoryReportItemOut(
                event_id=r_obj.id,
                event_type="RECEIPT",
                document_number=r_obj.receipt_number,
                transfer_number=row.transfer_number,
                source_warehouse_name=row.src_name,
                destination_warehouse_name=row.dst_name,
                event_date=r_obj.receipt_date,
                total_qty=_fmt4(acc + rej),
                accepted_qty=_fmt4(acc),
                rejected_qty=_fmt4(rej),
                actor_name=row.actor_name,
                notes=r_obj.notes,
            )
        )

    events.sort(key=lambda e: e.event_date, reverse=True)
    total = len(events)
    if export_all:
        page_items = events[:CSV_EXPORT_LIMIT]
    else:
        offset = (page - 1) * page_size
        page_items = events[offset : offset + page_size]

    return PaginatedReportOut(
        items=page_items,
        total=total,
        page=1 if export_all else page,
        page_size=len(page_items) if export_all else page_size,
        total_pages=1 if export_all else _total_pages(total, page_size),
        date_from=start,
        date_to=end,
        generated_at=now,
    )


# ---------------------------------------------------------------------------
# 5. Stock Valuation Report (Honest Availability Check)
# ---------------------------------------------------------------------------


def get_stock_valuation_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> StockValuationReportOut:
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    on_hand, _, _, _, _ = _inventory_totals(
        db, company_id=company_id, wh_ids=wh_ids, category_id=category_id
    )
    return StockValuationReportOut(
        generated_at=_utc_now(),
        available=False,
        costing_method=None,
        total_valuation=None,
        currency_code=None,
        explanation=VALUATION_UNAVAILABLE_EXPLANATION,
        required_costing_data=VALUATION_REQUIRED_DATA,
        total_active_products=_count_active_products(db, company_id=company_id, category_id=category_id),
        total_on_hand_qty=_fmt4(on_hand),
        warehouse_stock_context=_warehouse_breakdown_query(
            db, company_id=company_id, wh_ids=wh_ids, category_id=category_id
        ),
    )


# ---------------------------------------------------------------------------
# 6. Operational Overview Report
# ---------------------------------------------------------------------------


def get_overview_report(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    date_from: date | None = None,
    date_to: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    allowed_warehouse_ids: list[uuid.UUID] | None = None,
) -> OverviewReportOut:
    start, end = _default_date_range(date_from, date_to)
    wh_ids = _resolve_warehouse_scope(warehouse_id, allowed_warehouse_ids)
    now = _utc_now()

    on_hand, reserved, incoming, low_cnt, oos_cnt = _inventory_totals(
        db, company_id=company_id, wh_ids=wh_ids, category_id=category_id
    )
    wh_dist = _warehouse_breakdown_query(
        db, company_id=company_id, wh_ids=wh_ids, category_id=category_id
    )

    open_po_cnt = 0
    open_so_cnt = 0
    tr_transit_cnt = 0
    tr_transit_qty = ZERO4
    top_purchased: list[TopProductMetricOut] = []
    top_sold: list[TopProductMetricOut] = []

    if wh_ids is None or wh_ids:
        open_po_stmt = select(func.count(PurchaseOrder.id)).where(
            PurchaseOrder.status.in_(["SUBMITTED", "APPROVED", "PARTIALLY_RECEIVED"])
        )
        if company_id is not None:
            open_po_stmt = open_po_stmt.where(PurchaseOrder.company_id == company_id)
        if wh_ids is not None:
            open_po_stmt = open_po_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
        open_po_cnt = int(db.scalar(open_po_stmt) or 0)

        open_so_stmt = select(func.count(SalesOrder.id)).where(
            SalesOrder.status.in_(["SUBMITTED", "APPROVED", "PARTIALLY_FULFILLED"])
        )
        if company_id is not None:
            open_so_stmt = open_so_stmt.where(SalesOrder.company_id == company_id)
        if wh_ids is not None:
            open_so_stmt = open_so_stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
        open_so_cnt = int(db.scalar(open_so_stmt) or 0)

        in_transit_expr = (
            StockTransferLine.dispatched_qty
            - StockTransferLine.received_accepted_qty
            - StockTransferLine.received_rejected_qty
        )
        tr_stmt = _apply_transfer_wh_scope(
            select(
                func.count(func.distinct(StockTransfer.id)),
                func.coalesce(func.sum(in_transit_expr), 0),
            )
            .select_from(StockTransferLine)
            .join(StockTransfer, StockTransfer.id == StockTransferLine.transfer_id)
            .where(in_transit_expr > 0),
            wh_ids,
        )
        if company_id is not None:
            tr_stmt = tr_stmt.where(StockTransfer.company_id == company_id)
        t_cnt, t_qty = db.execute(tr_stmt).one()
        tr_transit_cnt = int(t_cnt or 0)
        tr_transit_qty = _q4(t_qty)

        # Top purchased products (by accepted received qty in range)
        tp_stmt = (
            select(
                Product.id,
                Product.sku,
                Product.name,
                Product.unit_of_measure,
                func.coalesce(func.sum(PurchaseOrderLine.received_accepted_qty), 0).label("qty"),
            )
            .select_from(PurchaseOrderLine)
            .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
            .join(Product, Product.id == PurchaseOrderLine.product_id)
            .where(
                PurchaseOrder.po_date >= start,
                PurchaseOrder.po_date <= end,
                PurchaseOrder.status != "CANCELLED",
                PurchaseOrderLine.received_accepted_qty > 0,
            )
            .group_by(Product.id, Product.sku, Product.name, Product.unit_of_measure)
            .order_by(func.sum(PurchaseOrderLine.received_accepted_qty).desc())
            .limit(8)
        )
        if company_id is not None:
            tp_stmt = tp_stmt.where(PurchaseOrder.company_id == company_id)
        if wh_ids is not None:
            tp_stmt = tp_stmt.where(PurchaseOrder.warehouse_id.in_(wh_ids))
        if category_id is not None:
            tp_stmt = tp_stmt.where(Product.category_id == category_id)
        top_purchased = [
            TopProductMetricOut(
                product_id=r[0],
                sku=r[1],
                product_name=r[2],
                unit_of_measure=r[3],
                quantity=_fmt4(r[4]),
            )
            for r in db.execute(tp_stmt).all()
        ]

        # Top fulfilled sales products (by fulfilled qty in range)
        ts_stmt = (
            select(
                Product.id,
                Product.sku,
                Product.name,
                Product.unit_of_measure,
                func.coalesce(func.sum(SalesOrderLine.fulfilled_qty), 0).label("qty"),
            )
            .select_from(SalesOrderLine)
            .join(SalesOrder, SalesOrder.id == SalesOrderLine.sales_order_id)
            .join(Product, Product.id == SalesOrderLine.product_id)
            .where(
                SalesOrder.order_date >= start,
                SalesOrder.order_date <= end,
                SalesOrder.status.notin_(["CANCELLED", "DRAFT"]),
                SalesOrderLine.fulfilled_qty > 0,
            )
            .group_by(Product.id, Product.sku, Product.name, Product.unit_of_measure)
            .order_by(func.sum(SalesOrderLine.fulfilled_qty).desc())
            .limit(8)
        )
        if company_id is not None:
            ts_stmt = ts_stmt.where(SalesOrder.company_id == company_id)
        if wh_ids is not None:
            ts_stmt = ts_stmt.where(SalesOrder.warehouse_id.in_(wh_ids))
        if category_id is not None:
            ts_stmt = ts_stmt.where(Product.category_id == category_id)
        top_sold = [
            TopProductMetricOut(
                product_id=r[0],
                sku=r[1],
                product_name=r[2],
                unit_of_measure=r[3],
                quantity=_fmt4(r[4]),
            )
            for r in db.execute(ts_stmt).all()
        ]

    gran = _auto_granularity(start, end)
    mov_rep = get_stock_movement_report(
        db,
        company_id=company_id,
        date_from=start,
        date_to=end,
        warehouse_id=warehouse_id,
        category_id=category_id,
        group_by=gran,
        page=1,
        page_size=1,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    pur_rep = get_purchase_summary_report(
        db,
        company_id=company_id,
        date_from=start,
        date_to=end,
        warehouse_id=warehouse_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    sal_rep = get_sales_summary_report(
        db,
        company_id=company_id,
        date_from=start,
        date_to=end,
        warehouse_id=warehouse_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    tr_rep = get_transfer_summary_report(
        db,
        company_id=company_id,
        date_from=start,
        date_to=end,
        warehouse_id=warehouse_id,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )
    low_stock = get_low_stock_report(
        db,
        company_id=company_id,
        warehouse_id=warehouse_id,
        category_id=category_id,
        page=1,
        page_size=8,
        allowed_warehouse_ids=allowed_warehouse_ids,
    )

    return OverviewReportOut(
        date_from=start,
        date_to=end,
        generated_at=now,
        total_products=_count_active_products(db, company_id=company_id, category_id=category_id),
        total_warehouses=_count_warehouses(db, company_id=company_id, wh_ids=wh_ids),
        total_on_hand_qty=_fmt4(on_hand),
        total_reserved_qty=_fmt4(reserved),
        total_available_qty=_fmt4(on_hand - reserved),
        total_incoming_qty=_fmt4(incoming),
        low_stock_count=low_cnt,
        out_of_stock_count=oos_cnt,
        open_purchase_orders=open_po_cnt,
        outstanding_sales_orders=open_so_cnt,
        transfers_in_transit_count=tr_transit_cnt,
        transfers_in_transit_qty=_fmt4(tr_transit_qty),
        stock_movements_over_time=[
            TimeSeriesPointOut(
                period=g.group_key,
                incoming_qty=g.total_incoming_qty,
                outgoing_qty=g.total_outgoing_qty,
                net_qty=g.net_change,
                order_count=g.entry_count,
            )
            for g in mov_rep.groups
        ],
        purchase_activity_over_time=pur_rep.activity_over_time,
        sales_activity_over_time=sal_rep.activity_over_time,
        transfer_activity_over_time=tr_rep.activity_over_time,
        warehouse_distribution=wh_dist,
        top_purchased_products=top_purchased,
        top_fulfilled_sales_products=top_sold,
        low_stock_products=low_stock.items,
    )
