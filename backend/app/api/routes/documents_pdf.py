import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.api.deps import (
    get_current_session,
    resolve_allowed_warehouse_ids,
    resolve_target_company_id,
)
from app.db.session import get_db
from app.models import (
    Company,
    GoodsIssue,
    GoodsIssueLine,
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReturn,
    PurchaseReturnLine,
    SalesOrder,
    SalesOrderLine,
    SalesReturn,
    SalesReturnLine,
    StockTransfer,
    StockTransferLine,
    UserRole,
)
from app.services.auth_service import AuthenticatedSession
from app.services.pdf_service import render_document_pdf

router = APIRouter(prefix="/documents/pdf", tags=["PDF Documents"])


def _pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _check_warehouse_access(actor_wh_ids: list[uuid.UUID] | None, target_wh_ids: list[uuid.UUID]) -> None:
    if actor_wh_ids is None:
        return
    if not any(w in actor_wh_ids for w in target_wh_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")


def _company_name(db: Session, company_id: uuid.UUID) -> str:
    c = db.get(Company, company_id)
    return c.name if c else "StockPilot Company"


@router.get("/purchase-orders/{po_id}")
def download_po_pdf(
    po_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    if auth.user.role == UserRole.WAREHOUSE_STAFF.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
    stmt = (
        select(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.warehouse),
            selectinload(PurchaseOrder.lines).joinedload(PurchaseOrderLine.product),
        )
        .where(PurchaseOrder.id == po_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(PurchaseOrder.company_id == cid)
    po = db.execute(stmt).unique().scalar_one_or_none()
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [po.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 75, 28), ("Qty", 245, 10), ("Unit Price", 310, 12), ("Line Total", 415, 14)]
    rows = [
        [
            ln.product.sku if ln.product else "",
            ln.product.name if ln.product else "",
            str(ln.ordered_qty),
            f"{po.currency_code} {ln.unit_price}",
            f"{po.currency_code} {ln.line_total}",
        ]
        for ln in po.lines
    ]
    pdf = render_document_pdf(
        doc_title="Purchase Order",
        doc_number=po.po_number,
        status=po.status,
        company_name=_company_name(db, po.company_id),
        metadata=[
            ("Supplier", po.supplier.name if po.supplier else "—"),
            ("Warehouse", po.warehouse.name if po.warehouse else "—"),
            ("PO Date", str(po.po_date)),
            ("Expected Delivery", str(po.expected_delivery_date or "—")),
        ],
        columns=cols,
        rows=rows,
        totals=[
            ("Subtotal", f"{po.currency_code} {po.subtotal_amount}"),
            ("Tax", f"{po.currency_code} {po.tax_amount}"),
            ("Grand Total", f"{po.currency_code} {po.grand_total}"),
        ],
        footer_notes=["Authorized Signature: ____________________________   Date: ______________"],
    )
    return _pdf_response(pdf, f"{po.po_number}.pdf")


@router.get("/goods-receipts/{receipt_id}")
def download_grn_pdf(
    receipt_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(GoodsReceipt)
        .options(
            joinedload(GoodsReceipt.warehouse),
            selectinload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
        )
        .where(GoodsReceipt.id == receipt_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(GoodsReceipt.company_id == cid)
    gr = db.execute(stmt).unique().scalar_one_or_none()
    if gr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods receipt not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [gr.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 80, 30), ("Accepted", 280, 12), ("Rejected", 380, 12)]
    rows = [
        [ln.product.sku if ln.product else "", ln.product.name if ln.product else "", str(ln.accepted_qty), str(ln.rejected_qty)]
        for ln in gr.lines
    ]
    pdf = render_document_pdf(
        doc_title="Goods Receipt Note (GRN)",
        doc_number=gr.receipt_number,
        status=gr.status,
        company_name=_company_name(db, gr.company_id),
        metadata=[
            ("Warehouse", gr.warehouse.name if gr.warehouse else "—"),
            ("Receipt Date", str(gr.receipt_date)),
            ("Supplier Ref", gr.supplier_reference or "—"),
        ],
        columns=cols,
        rows=rows,
        footer_notes=["Received By: ____________________________   Date: ______________"],
    )
    return _pdf_response(pdf, f"{gr.receipt_number}.pdf")


@router.get("/sales-orders/{so_id}")
def download_so_pdf(
    so_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(SalesOrder)
        .options(
            joinedload(SalesOrder.customer),
            joinedload(SalesOrder.warehouse),
            selectinload(SalesOrder.lines).joinedload(SalesOrderLine.product),
        )
        .where(SalesOrder.id == so_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(SalesOrder.company_id == cid)
    so = db.execute(stmt).unique().scalar_one_or_none()
    if so is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sales order not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [so.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 75, 28), ("Qty", 245, 10), ("Unit Price", 310, 12), ("Line Total", 415, 14)]
    rows = [
        [
            ln.product.sku if ln.product else "",
            ln.product.name if ln.product else "",
            str(ln.ordered_qty),
            f"{so.currency_code} {ln.unit_price}",
            f"{so.currency_code} {ln.line_total}",
        ]
        for ln in so.lines
    ]
    pdf = render_document_pdf(
        doc_title="Sales Order",
        doc_number=so.so_number,
        status=so.status,
        company_name=_company_name(db, so.company_id),
        metadata=[
            ("Customer", so.customer.name if so.customer else "—"),
            ("Warehouse", so.warehouse.name if so.warehouse else "—"),
            ("Order Date", str(so.order_date)),
            ("Requested Delivery", str(so.requested_delivery_date or "—")),
        ],
        columns=cols,
        rows=rows,
        totals=[
            ("Subtotal", f"{so.currency_code} {so.subtotal_amount}"),
            ("Tax", f"{so.currency_code} {so.tax_amount}"),
            ("Grand Total", f"{so.currency_code} {so.grand_total}"),
        ],
        footer_notes=["Authorized Signature: ____________________________   Date: ______________"],
    )
    return _pdf_response(pdf, f"{so.so_number}.pdf")


@router.get("/goods-issues/{issue_id}")
def download_gi_pdf(
    issue_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(GoodsIssue)
        .options(
            joinedload(GoodsIssue.warehouse),
            selectinload(GoodsIssue.lines).joinedload(GoodsIssueLine.product),
        )
        .where(GoodsIssue.id == issue_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(GoodsIssue.company_id == cid)
    gi = db.execute(stmt).unique().scalar_one_or_none()
    if gi is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods issue not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [gi.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 85, 34), ("Issued Qty", 360, 14)]
    rows = [
        [ln.product.sku if ln.product else "", ln.product.name if ln.product else "", str(ln.issued_qty)]
        for ln in gi.lines
    ]
    pdf = render_document_pdf(
        doc_title="Goods Issue Note (GI)",
        doc_number=gi.issue_number,
        status=gi.status,
        company_name=_company_name(db, gi.company_id),
        metadata=[
            ("Warehouse", gi.warehouse.name if gi.warehouse else "—"),
            ("Issue Date", str(gi.issue_date)),
        ],
        columns=cols,
        rows=rows,
        footer_notes=["Issued By: ____________________________   Date: ______________"],
    )
    return _pdf_response(pdf, f"{gi.issue_number}.pdf")


@router.get("/stock-transfers/{transfer_id}")
def download_transfer_pdf(
    transfer_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(StockTransfer)
        .options(
            joinedload(StockTransfer.source_warehouse),
            joinedload(StockTransfer.destination_warehouse),
            selectinload(StockTransfer.lines).joinedload(StockTransferLine.product),
        )
        .where(StockTransfer.id == transfer_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(StockTransfer.company_id == cid)
    tr = db.execute(stmt).unique().scalar_one_or_none()
    if tr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock transfer not found.")
    _check_warehouse_access(
        resolve_allowed_warehouse_ids(auth.user),
        [tr.source_warehouse_id, tr.destination_warehouse_id],
    )

    cols = [("SKU", 0, 14), ("Product", 75, 28), ("Requested", 250, 10), ("Dispatched", 330, 10), ("Received", 420, 10)]
    rows = [
        [
            ln.product.sku if ln.product else "",
            ln.product.name if ln.product else "",
            str(ln.requested_qty),
            str(ln.dispatched_qty),
            str(ln.received_accepted_qty),
        ]
        for ln in tr.lines
    ]
    pdf = render_document_pdf(
        doc_title="Stock Transfer",
        doc_number=tr.transfer_number,
        status=tr.status,
        company_name=_company_name(db, tr.company_id),
        metadata=[
            ("Source WH", tr.source_warehouse.name if tr.source_warehouse else "—"),
            ("Destination WH", tr.destination_warehouse.name if tr.destination_warehouse else "—"),
        ],
        columns=cols,
        rows=rows,
        footer_notes=["Dispatched By: ___________________   Received By: ___________________"],
    )
    return _pdf_response(pdf, f"{tr.transfer_number}.pdf")


@router.get("/purchase-returns/{return_id}")
def download_purchase_return_pdf(
    return_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(PurchaseReturn)
        .options(
            joinedload(PurchaseReturn.warehouse),
            selectinload(PurchaseReturn.lines).joinedload(PurchaseReturnLine.product),
        )
        .where(PurchaseReturn.id == return_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(PurchaseReturn.company_id == cid)
    pr = db.execute(stmt).unique().scalar_one_or_none()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase return not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [pr.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 85, 34), ("Returned Qty", 360, 14)]
    rows = [
        [ln.product.sku if ln.product else "", ln.product.name if ln.product else "", str(ln.return_qty)]
        for ln in pr.lines
    ]
    pdf = render_document_pdf(
        doc_title="Purchase Return",
        doc_number=pr.return_number,
        status=pr.status,
        company_name=_company_name(db, pr.company_id),
        metadata=[
            ("Warehouse", pr.warehouse.name if pr.warehouse else "—"),
            ("Reason", pr.reason),
        ],
        columns=cols,
        rows=rows,
    )
    return _pdf_response(pdf, f"{pr.return_number}.pdf")


@router.get("/sales-returns/{return_id}")
def download_sales_return_pdf(
    return_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    stmt = (
        select(SalesReturn)
        .options(
            joinedload(SalesReturn.warehouse),
            selectinload(SalesReturn.lines).joinedload(SalesReturnLine.product),
        )
        .where(SalesReturn.id == return_id)
    )
    cid = resolve_target_company_id(auth.user)
    if cid is not None:
        stmt = stmt.where(SalesReturn.company_id == cid)
    sr = db.execute(stmt).unique().scalar_one_or_none()
    if sr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sales return not found.")
    _check_warehouse_access(resolve_allowed_warehouse_ids(auth.user), [sr.warehouse_id])

    cols = [("SKU", 0, 14), ("Product", 80, 30), ("Accepted", 280, 12), ("Rejected", 380, 12)]
    rows = [
        [ln.product.sku if ln.product else "", ln.product.name if ln.product else "", str(ln.accepted_qty), str(ln.rejected_qty)]
        for ln in sr.lines
    ]
    pdf = render_document_pdf(
        doc_title="Sales Return",
        doc_number=sr.return_number,
        status=sr.status,
        company_name=_company_name(db, sr.company_id),
        metadata=[
            ("Warehouse", sr.warehouse.name if sr.warehouse else "—"),
            ("Reason", sr.reason),
        ],
        columns=cols,
        rows=rows,
    )
    return _pdf_response(pdf, f"{sr.return_number}.pdf")
