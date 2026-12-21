from datetime import date, datetime
from typing import Generic, Literal, TypeVar
import uuid

from pydantic import BaseModel, Field

T = TypeVar("T")


class CurrencyTotalOut(BaseModel):
    currency_code: str
    amount: str


class PaginatedReportOut(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int
    date_from: date | None = None
    date_to: date | None = None
    generated_at: datetime


class TimeSeriesPointOut(BaseModel):
    period: str
    incoming_qty: str = "0.0000"
    outgoing_qty: str = "0.0000"
    net_qty: str = "0.0000"
    order_count: int = 0
    quantity: str = "0.0000"


class WarehouseBreakdownOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_count: int
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str
    low_stock_count: int
    out_of_stock_count: int


class CategoryBreakdownOut(BaseModel):
    category_id: uuid.UUID
    category_code: str
    category_name: str
    product_count: int
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str


class TopProductMetricOut(BaseModel):
    product_id: uuid.UUID
    sku: str
    product_name: str
    unit_of_measure: str
    quantity: str
    currency_code: str | None = None
    value: str | None = None


class LowStockItemOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    category_name: str
    unit_of_measure: str
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str
    low_stock_threshold: str
    suggested_replenishment_qty: str | None = None
    stock_status: Literal["LOW_STOCK", "OUT_OF_STOCK"]


class OverviewReportOut(BaseModel):
    date_from: date
    date_to: date
    generated_at: datetime
    total_products: int
    total_warehouses: int
    total_on_hand_qty: str
    total_reserved_qty: str
    total_available_qty: str
    total_incoming_qty: str
    low_stock_count: int
    out_of_stock_count: int
    open_purchase_orders: int
    outstanding_sales_orders: int
    transfers_in_transit_count: int
    transfers_in_transit_qty: str
    stock_movements_over_time: list[TimeSeriesPointOut]
    purchase_activity_over_time: list[TimeSeriesPointOut]
    sales_activity_over_time: list[TimeSeriesPointOut]
    transfer_activity_over_time: list[TimeSeriesPointOut]
    warehouse_distribution: list[WarehouseBreakdownOut]
    top_purchased_products: list[TopProductMetricOut]
    top_fulfilled_sales_products: list[TopProductMetricOut]
    low_stock_products: list[LowStockItemOut]


class InventorySummaryReportOut(BaseModel):
    generated_at: datetime
    total_active_products: int
    total_warehouses: int
    total_on_hand_qty: str
    total_reserved_qty: str
    total_available_qty: str
    total_incoming_qty: str
    total_inventory_value: str | None = None
    valuation_available: bool = False
    valuation_note: str
    low_stock_count: int
    out_of_stock_count: int
    warehouse_breakdown: list[WarehouseBreakdownOut]
    category_breakdown: list[CategoryBreakdownOut]


class CurrentStockItemOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    category_id: uuid.UUID
    category_name: str
    unit_of_measure: str
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str
    low_stock_threshold: str
    stock_status: Literal["IN_STOCK", "LOW_STOCK", "OUT_OF_STOCK"]


class MovementSummaryGroupOut(BaseModel):
    group_key: str
    label: str
    opening_balance: str | None = None
    total_incoming_qty: str
    total_outgoing_qty: str
    net_change: str
    closing_balance: str | None = None
    entry_count: int


class StockMovementItemOut(BaseModel):
    id: uuid.UUID
    transaction_date: datetime
    movement_type: str
    reference_type: str
    reference_label: str
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    unit_of_measure: str
    quantity_delta: str
    previous_on_hand: str
    new_on_hand: str
    performed_by_name: str


class StockMovementReportOut(BaseModel):
    date_from: date
    date_to: date
    group_by: Literal["day", "week", "month", "product", "warehouse"]
    generated_at: datetime
    opening_balance: str
    total_incoming_qty: str
    total_outgoing_qty: str
    closing_balance: str
    groups: list[MovementSummaryGroupOut]
    items: list[StockMovementItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class PurchaseSummaryReportOut(BaseModel):
    date_from: date
    date_to: date
    generated_at: datetime
    total_purchase_orders: int
    draft_orders: int
    submitted_orders: int
    approved_orders: int
    partially_received_orders: int
    fully_received_orders: int
    cancelled_orders: int
    ordered_values_by_currency: list[CurrencyTotalOut]
    total_ordered_qty: str
    total_received_accepted_qty: str
    total_rejected_qty: str
    outstanding_qty: str
    accepted_receipt_values_by_currency: list[CurrencyTotalOut]
    activity_over_time: list[TimeSeriesPointOut]


class PurchaseOrderReportItemOut(BaseModel):
    id: uuid.UUID
    po_number: str
    supplier_id: uuid.UUID
    supplier_name: str
    warehouse_id: uuid.UUID
    warehouse_name: str
    po_date: date
    expected_delivery_date: date | None = None
    status: str
    currency_code: str
    ordered_amount: str
    ordered_qty: str
    received_accepted_qty: str
    outstanding_qty: str


class SupplierPurchaseReportItemOut(BaseModel):
    supplier_id: uuid.UUID
    supplier_code: str
    supplier_name: str
    purchase_order_count: int
    currency_code: str
    total_ordered_value: str
    total_accepted_received_value: str
    outstanding_qty: str
    last_purchase_date: date | None = None


class ProductPurchaseHistoryItemOut(BaseModel):
    po_line_id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    product_name: str
    supplier_id: uuid.UUID
    supplier_name: str
    po_number: str
    po_date: date
    warehouse_name: str
    ordered_qty: str
    accepted_received_qty: str
    rejected_qty: str
    unit_purchase_price: str
    currency_code: str
    receipt_status: str


class GoodsReceiptReportItemOut(BaseModel):
    id: uuid.UUID
    receipt_number: str
    po_number: str
    supplier_name: str
    warehouse_name: str
    receipt_date: datetime
    accepted_qty: str
    rejected_qty: str
    received_by_name: str
    status: str


class SalesSummaryReportOut(BaseModel):
    date_from: date
    date_to: date
    generated_at: datetime
    total_sales_orders: int
    draft_orders: int
    submitted_orders: int
    approved_orders: int
    partially_fulfilled_orders: int
    fully_fulfilled_orders: int
    cancelled_orders: int
    ordered_values_by_currency: list[CurrencyTotalOut]
    fulfilled_values_by_currency: list[CurrencyTotalOut]
    total_ordered_qty: str
    total_fulfilled_qty: str
    outstanding_fulfilment_qty: str
    activity_over_time: list[TimeSeriesPointOut]


class SalesOrderReportItemOut(BaseModel):
    id: uuid.UUID
    so_number: str
    customer_id: uuid.UUID
    customer_name: str
    warehouse_id: uuid.UUID
    warehouse_name: str
    order_date: date
    requested_delivery_date: date | None = None
    status: str
    currency_code: str
    ordered_amount: str
    ordered_qty: str
    fulfilled_qty: str
    outstanding_qty: str


class CustomerSalesReportItemOut(BaseModel):
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    sales_order_count: int
    currency_code: str
    total_ordered_value: str
    total_fulfilled_value: str
    last_order_date: date | None = None


class ProductSalesReportItemOut(BaseModel):
    product_id: uuid.UUID
    sku: str
    product_name: str
    unit_of_measure: str
    currency_code: str
    quantity_ordered: str
    quantity_fulfilled: str
    outstanding_qty: str
    ordered_sales_value: str
    fulfilled_sales_value: str
    average_selling_price: str | None = None


class GoodsIssueReportItemOut(BaseModel):
    id: uuid.UUID
    gi_line_id: uuid.UUID
    issue_number: str
    so_number: str
    customer_name: str
    warehouse_name: str
    issue_date: datetime
    product_id: uuid.UUID
    sku: str
    product_name: str
    issued_qty: str
    issued_by_name: str


class TransferSummaryReportOut(BaseModel):
    date_from: date
    date_to: date
    generated_at: datetime
    total_transfers: int
    draft_transfers: int
    submitted_transfers: int
    approved_transfers: int
    partially_received_transfers: int
    fully_received_transfers: int
    cancelled_transfers: int
    total_dispatched_qty: str
    total_accepted_received_qty: str
    total_rejected_qty: str
    outstanding_in_transit_qty: str
    activity_over_time: list[TimeSeriesPointOut]


class TransferOrderReportItemOut(BaseModel):
    id: uuid.UUID
    transfer_number: str
    source_warehouse_id: uuid.UUID
    source_warehouse_name: str
    destination_warehouse_id: uuid.UUID
    destination_warehouse_name: str
    transfer_date: date
    expected_arrival_date: date | None = None
    status: str
    product_count: int
    dispatched_qty: str
    received_accepted_qty: str
    rejected_qty: str
    outstanding_qty: str


class TransferInTransitReportItemOut(BaseModel):
    transfer_id: uuid.UUID
    transfer_number: str
    source_warehouse_name: str
    destination_warehouse_name: str
    product_id: uuid.UUID
    sku: str
    product_name: str
    unit_of_measure: str
    dispatched_qty: str
    accepted_received_qty: str
    rejected_qty: str
    remaining_in_transit_qty: str
    dispatch_date: datetime | None = None
    expected_arrival_date: date | None = None


class TransferHistoryReportItemOut(BaseModel):
    event_id: uuid.UUID
    event_type: Literal["DISPATCH", "RECEIPT"]
    document_number: str
    transfer_number: str
    source_warehouse_name: str
    destination_warehouse_name: str
    event_date: datetime
    total_qty: str
    accepted_qty: str | None = None
    rejected_qty: str | None = None
    actor_name: str
    notes: str | None = None


class StockValuationReportOut(BaseModel):
    generated_at: datetime
    available: bool = False
    costing_method: str | None = None
    total_valuation: str | None = None
    currency_code: str | None = None
    explanation: str
    required_costing_data: list[str] = Field(default_factory=list)
    total_active_products: int
    total_on_hand_qty: str
    warehouse_stock_context: list[WarehouseBreakdownOut] = Field(default_factory=list)
