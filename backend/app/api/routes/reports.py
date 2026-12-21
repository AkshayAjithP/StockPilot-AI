from datetime import date
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import (
    require_report_reader,
    resolve_allowed_warehouse_ids,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.schemas.inventory import PaginatedResponse, StockLedgerItemOut
from app.schemas.reports import (
    CurrentStockItemOut,
    CustomerSalesReportItemOut,
    GoodsIssueReportItemOut,
    GoodsReceiptReportItemOut,
    InventorySummaryReportOut,
    LowStockItemOut,
    OverviewReportOut,
    PaginatedReportOut,
    ProductPurchaseHistoryItemOut,
    ProductSalesReportItemOut,
    PurchaseOrderReportItemOut,
    PurchaseSummaryReportOut,
    SalesOrderReportItemOut,
    SalesSummaryReportOut,
    StockMovementReportOut,
    StockValuationReportOut,
    SupplierPurchaseReportItemOut,
    TransferHistoryReportItemOut,
    TransferInTransitReportItemOut,
    TransferOrderReportItemOut,
    TransferSummaryReportOut,
)
from app.services.auth_service import AuthenticatedSession
from app.services.report_service import (
    ReportError,
    build_csv,
    get_current_stock_report,
    get_customer_sales_report,
    get_goods_issues_report,
    get_goods_receipts_report,
    get_inventory_summary_report,
    get_low_stock_report,
    get_overview_report,
    get_product_purchases_report,
    get_product_sales_report,
    get_purchase_orders_report,
    get_purchase_summary_report,
    get_sales_orders_report,
    get_sales_summary_report,
    get_stock_ledger_report,
    get_stock_movement_report,
    get_stock_valuation_report,
    get_supplier_purchases_report,
    get_transfer_history_report,
    get_transfer_in_transit_report,
    get_transfer_orders_report,
    get_transfer_summary_report,
)

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])


def _csv_response(filename: str, content: str) -> Response:
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _date_filename(prefix: str, date_from: date | None = None, date_to: date | None = None) -> str:
    if date_from and date_to:
        return f"stockpilot-{prefix}-{date_from.isoformat()}-to-{date_to.isoformat()}.csv"
    return f"stockpilot-{prefix}-{date.today().isoformat()}.csv"


# ---------------------------------------------------------------------------
# Operational Overview
# ---------------------------------------------------------------------------


@router.get("/overview", response_model=OverviewReportOut)
def overview_report(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> OverviewReportOut:
    try:
        return get_overview_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Inventory Reports
# ---------------------------------------------------------------------------


@router.get("/inventory/summary", response_model=InventorySummaryReportOut)
def inventory_summary(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> InventorySummaryReportOut:
    try:
        return get_inventory_summary_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            category_id=category_id,
            product_id=product_id,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/inventory/current-stock", response_model=PaginatedReportOut[CurrentStockItemOut])
def current_stock(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    stock_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_current_stock_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            category_id=category_id,
            product_id=product_id,
            stock_status=stock_status,
            search=search,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Current Stock Report",
                filter_context={"Stock Status": stock_status or "", "Search": search or ""},
                headers=[
                    "SKU", "Product", "Category", "Warehouse Code", "Warehouse", "UOM",
                    "On Hand", "Reserved", "Available", "Incoming", "Threshold", "Status",
                ],
                rows=[
                    [
                        i.sku, i.product_name, i.category_name, i.warehouse_code, i.warehouse_name,
                        i.unit_of_measure, i.on_hand_qty, i.reserved_qty, i.available_qty,
                        i.incoming_qty, i.low_stock_threshold, i.stock_status,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("current-stock"), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/inventory/low-stock", response_model=PaginatedReportOut[LowStockItemOut])
def low_stock(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    stock_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_low_stock_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            category_id=category_id,
            product_id=product_id,
            stock_status=stock_status,
            search=search,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Low Stock Report",
                filter_context={"Stock Status": stock_status or "", "Search": search or ""},
                headers=[
                    "SKU", "Product", "Category", "Warehouse", "UOM", "On Hand", "Available",
                    "Incoming", "Threshold", "Suggested Replenishment", "Status",
                ],
                rows=[
                    [
                        i.sku, i.product_name, i.category_name, i.warehouse_name, i.unit_of_measure,
                        i.on_hand_qty, i.available_qty, i.incoming_qty, i.low_stock_threshold,
                        i.suggested_replenishment_qty or "", i.stock_status,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("low-stock"), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/inventory/movements", response_model=StockMovementReportOut)
def stock_movements(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    movement_type: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    group_by: str = Query(default="day"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_stock_movement_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            category_id=category_id,
            movement_type=movement_type,
            date_from=date_from,
            date_to=date_to,
            group_by=group_by,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Stock Movement Report",
                filter_context={
                    "Date From": rep.date_from.isoformat(),
                    "Date To": rep.date_to.isoformat(),
                    "Group By": rep.group_by,
                    "Movement Type": movement_type or "",
                    "Opening Balance": rep.opening_balance,
                    "Closing Balance": rep.closing_balance,
                },
                headers=[
                    "Transaction Date", "Movement Type", "Reference", "Warehouse", "SKU",
                    "Product", "UOM", "Quantity Delta", "Previous Balance", "New Balance", "Performed By",
                ],
                rows=[
                    [
                        i.transaction_date.isoformat(), i.movement_type, i.reference_label,
                        i.warehouse_name, i.sku, i.product_name, i.unit_of_measure,
                        i.quantity_delta, i.previous_on_hand, i.new_on_hand, i.performed_by_name,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("stock-movements", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/inventory/ledger", response_model=PaginatedResponse[StockLedgerItemOut])
def stock_ledger_report(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    movement_type: str | None = Query(default=None),
    reference_type: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_stock_ledger_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            movement_type=movement_type,
            reference_type=reference_type,
            date_from=date_from,
            date_to=date_to,
            search=search,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Stock Ledger Report",
                filter_context={
                    "Date From": date_from.isoformat() if date_from else "",
                    "Date To": date_to.isoformat() if date_to else "",
                    "Movement Type": movement_type or "",
                    "Search": search or "",
                },
                headers=[
                    "Transaction Date", "Reference", "SKU", "Product", "Warehouse",
                    "Movement Type", "Quantity Delta", "Previous Balance", "New Balance", "Performed By", "Remarks",
                ],
                rows=[
                    [
                        i.transaction_date.isoformat(),
                        i.reference_label or i.reference_type,
                        i.product.sku,
                        i.product.name,
                        i.warehouse.name,
                        i.movement_type,
                        i.quantity_delta,
                        i.previous_balance,
                        i.new_balance,
                        i.created_by_user.full_name if i.created_by_user else str(i.created_by),
                        i.remarks or "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("stock-ledger", date_from, date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Purchase Reports
# ---------------------------------------------------------------------------


@router.get("/purchases/summary", response_model=PurchaseSummaryReportOut)
def purchase_summary(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> PurchaseSummaryReportOut:
    try:
        return get_purchase_summary_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            supplier_id=supplier_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/purchases/orders", response_model=PaginatedReportOut[PurchaseOrderReportItemOut])
def purchase_orders(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_purchase_orders_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            supplier_id=supplier_id,
            status=status,
            search=search,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Purchase Order Report",
                filter_context={
                    "Date From": rep.date_from.isoformat() if rep.date_from else "",
                    "Date To": rep.date_to.isoformat() if rep.date_to else "",
                    "Status": status or "",
                },
                headers=[
                    "PO Number", "Supplier", "Warehouse", "PO Date", "Expected Delivery",
                    "Status", "Currency", "Ordered Amount", "Ordered Qty", "Accepted Received Qty", "Outstanding Qty",
                ],
                rows=[
                    [
                        i.po_number, i.supplier_name, i.warehouse_name, i.po_date.isoformat(),
                        i.expected_delivery_date.isoformat() if i.expected_delivery_date else "",
                        i.status, i.currency_code, i.ordered_amount, i.ordered_qty,
                        i.received_accepted_qty, i.outstanding_qty,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("purchase-orders", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/purchases/suppliers", response_model=PaginatedReportOut[SupplierPurchaseReportItemOut])
def supplier_purchases(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_supplier_purchases_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            supplier_id=supplier_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Supplier Purchase Report",
                headers=[
                    "Supplier Code", "Supplier Name", "PO Count", "Currency",
                    "Ordered Value", "Accepted Received Value", "Outstanding Qty", "Last Purchase Date",
                ],
                rows=[
                    [
                        i.supplier_code, i.supplier_name, i.purchase_order_count, i.currency_code,
                        i.total_ordered_value, i.total_accepted_received_value, i.outstanding_qty,
                        i.last_purchase_date.isoformat() if i.last_purchase_date else "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("supplier-purchases", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/purchases/products", response_model=PaginatedReportOut[ProductPurchaseHistoryItemOut])
def product_purchases(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_product_purchases_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            supplier_id=supplier_id,
            product_id=product_id,
            category_id=category_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Product Purchase History",
                headers=[
                    "SKU", "Product", "Supplier", "PO Number", "Order Date", "Warehouse",
                    "Ordered Qty", "Accepted Qty", "Rejected Qty", "Unit Price", "Currency", "Status",
                ],
                rows=[
                    [
                        i.sku, i.product_name, i.supplier_name, i.po_number, i.po_date.isoformat(),
                        i.warehouse_name, i.ordered_qty, i.accepted_received_qty, i.rejected_qty,
                        i.unit_purchase_price, i.currency_code, i.receipt_status,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("product-purchases", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/purchases/receipts", response_model=PaginatedReportOut[GoodsReceiptReportItemOut])
def goods_receipts(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    supplier_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_goods_receipts_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            supplier_id=supplier_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Goods Receipt Report",
                headers=[
                    "GRN Number", "PO Number", "Supplier", "Warehouse", "Receipt Date",
                    "Accepted Qty", "Rejected Qty", "Received By", "Status",
                ],
                rows=[
                    [
                        i.receipt_number, i.po_number, i.supplier_name, i.warehouse_name,
                        i.receipt_date.isoformat(), i.accepted_qty, i.rejected_qty,
                        i.received_by_name, i.status,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("goods-receipts", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Sales Reports
# ---------------------------------------------------------------------------


@router.get("/sales/summary", response_model=SalesSummaryReportOut)
def sales_summary(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> SalesSummaryReportOut:
    try:
        return get_sales_summary_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            customer_id=customer_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sales/orders", response_model=PaginatedReportOut[SalesOrderReportItemOut])
def sales_orders(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_sales_orders_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            customer_id=customer_id,
            status=status,
            search=search,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Sales Order Report",
                headers=[
                    "SO Number", "Customer", "Warehouse", "Order Date", "Requested Delivery",
                    "Status", "Currency", "Ordered Amount", "Ordered Qty", "Fulfilled Qty", "Outstanding Qty",
                ],
                rows=[
                    [
                        i.so_number, i.customer_name, i.warehouse_name, i.order_date.isoformat(),
                        i.requested_delivery_date.isoformat() if i.requested_delivery_date else "",
                        i.status, i.currency_code, i.ordered_amount, i.ordered_qty,
                        i.fulfilled_qty, i.outstanding_qty,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("sales-orders", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sales/customers", response_model=PaginatedReportOut[CustomerSalesReportItemOut])
def customer_sales(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_customer_sales_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            customer_id=customer_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Customer Sales Report",
                headers=[
                    "Customer Code", "Customer Name", "SO Count", "Currency",
                    "Ordered Value", "Fulfilled Value", "Last Order Date",
                ],
                rows=[
                    [
                        i.customer_code, i.customer_name, i.sales_order_count, i.currency_code,
                        i.total_ordered_value, i.total_fulfilled_value,
                        i.last_order_date.isoformat() if i.last_order_date else "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("customer-sales", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sales/products", response_model=PaginatedReportOut[ProductSalesReportItemOut])
def product_sales(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_product_sales_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            customer_id=customer_id,
            product_id=product_id,
            category_id=category_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Product Sales Report",
                headers=[
                    "SKU", "Product", "UOM", "Currency", "Qty Ordered", "Qty Fulfilled",
                    "Outstanding Qty", "Ordered Sales Value", "Fulfilled Sales Value", "Avg Selling Price",
                ],
                rows=[
                    [
                        i.sku, i.product_name, i.unit_of_measure, i.currency_code,
                        i.quantity_ordered, i.quantity_fulfilled, i.outstanding_qty,
                        i.ordered_sales_value, i.fulfilled_sales_value, i.average_selling_price or "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("product-sales", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/sales/goods-issues", response_model=PaginatedReportOut[GoodsIssueReportItemOut])
def goods_issues(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_goods_issues_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            customer_id=customer_id,
            product_id=product_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Goods Issue Report",
                headers=[
                    "GI Number", "SO Number", "Customer", "Warehouse", "Issue Date",
                    "SKU", "Product", "Issued Qty", "Issued By",
                ],
                rows=[
                    [
                        i.issue_number, i.so_number, i.customer_name, i.warehouse_name,
                        i.issue_date.isoformat(), i.sku, i.product_name, i.issued_qty, i.issued_by_name,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("goods-issues", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Stock Transfer Reports
# ---------------------------------------------------------------------------


@router.get("/transfers/summary", response_model=TransferSummaryReportOut)
def transfer_summary(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> TransferSummaryReportOut:
    try:
        return get_transfer_summary_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/transfers/orders", response_model=PaginatedReportOut[TransferOrderReportItemOut])
def transfer_orders(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_transfer_orders_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            status=status,
            search=search,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Warehouse Transfer Report",
                headers=[
                    "Transfer Number", "Source Warehouse", "Destination Warehouse", "Transfer Date",
                    "Expected Arrival", "Status", "Product Count", "Dispatched Qty",
                    "Accepted Received Qty", "Rejected Qty", "Outstanding Qty",
                ],
                rows=[
                    [
                        i.transfer_number, i.source_warehouse_name, i.destination_warehouse_name,
                        i.transfer_date.isoformat(),
                        i.expected_arrival_date.isoformat() if i.expected_arrival_date else "",
                        i.status, i.product_count, i.dispatched_qty, i.received_accepted_qty,
                        i.rejected_qty, i.outstanding_qty,
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("transfers", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/transfers/in-transit", response_model=PaginatedReportOut[TransferInTransitReportItemOut])
def transfer_in_transit(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_transfer_in_transit_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            product_id=product_id,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Stock in Transit Report",
                headers=[
                    "Transfer Number", "Source Warehouse", "Destination Warehouse", "SKU", "Product",
                    "UOM", "Dispatched Qty", "Accepted Received Qty", "Rejected Qty",
                    "Remaining In-Transit Qty", "Dispatch Date", "Expected Arrival",
                ],
                rows=[
                    [
                        i.transfer_number, i.source_warehouse_name, i.destination_warehouse_name,
                        i.sku, i.product_name, i.unit_of_measure, i.dispatched_qty,
                        i.accepted_received_qty, i.rejected_qty, i.remaining_in_transit_qty,
                        i.dispatch_date.isoformat() if i.dispatch_date else "",
                        i.expected_arrival_date.isoformat() if i.expected_arrival_date else "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("stock-in-transit"), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/transfers/history", response_model=PaginatedReportOut[TransferHistoryReportItemOut])
def transfer_history(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    export: str | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
):
    try:
        is_csv = (export or "").lower() == "csv"
        rep = get_transfer_history_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
            export_all=is_csv,
        )
        if is_csv:
            csv_text = build_csv(
                report_title="Stock Transfer History",
                headers=[
                    "Event Type", "Document Number", "Transfer Number", "Source Warehouse",
                    "Destination Warehouse", "Event Date", "Total Qty", "Accepted Qty",
                    "Rejected Qty", "Performed By", "Notes",
                ],
                rows=[
                    [
                        i.event_type, i.document_number, i.transfer_number,
                        i.source_warehouse_name, i.destination_warehouse_name,
                        i.event_date.isoformat(), i.total_qty, i.accepted_qty or "",
                        i.rejected_qty or "", i.actor_name, i.notes or "",
                    ]
                    for i in rep.items
                ],
            )
            return _csv_response(_date_filename("transfer-history", rep.date_from, rep.date_to), csv_text)
        return rep
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Stock Valuation Report
# ---------------------------------------------------------------------------


@router.get("/valuation", response_model=StockValuationReportOut)
def stock_valuation(
    company_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_report_reader),
    db: Session = Depends(get_db),
) -> StockValuationReportOut:
    try:
        return get_stock_valuation_report(
            db,
            company_id=resolve_list_company_id(auth_session.user, company_id),
            warehouse_id=warehouse_id,
            category_id=category_id,
            allowed_warehouse_ids=resolve_allowed_warehouse_ids(auth_session.user),
        )
    except ReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
