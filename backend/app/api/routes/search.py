import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_session,
    resolve_allowed_warehouse_ids,
    resolve_list_company_id,
)
from app.db.session import get_db
from app.models import (
    Category,
    Customer,
    GoodsIssue,
    GoodsReceipt,
    Product,
    PurchaseOrder,
    SalesOrder,
    StockTransfer,
    Supplier,
    User,
    UserRole,
    Warehouse,
)
from app.services.auth_service import AuthenticatedSession

router = APIRouter(prefix="/search", tags=["Global Search"])


class SearchResultItem(BaseModel):
    entity_type: str
    id: str
    title: str
    subtitle: str
    href: str


class GlobalSearchResponse(BaseModel):
    query: str
    groups: dict[str, list[SearchResultItem]]
    total: int


@router.get("", response_model=GlobalSearchResponse)
def global_search(
    q: str = Query(..., min_length=1, max_length=120),
    company_id: uuid.UUID | None = Query(default=None),
    limit_per_group: int = Query(default=5, ge=1, le=10),
    auth: AuthenticatedSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    term = q.strip()
    if not term:
        return GlobalSearchResponse(query=term, groups={}, total=0)

    pattern = f"%{term}%"
    actor = auth.user
    scoped_company = resolve_list_company_id(actor, company_id)
    allowed_wh = resolve_allowed_warehouse_ids(actor)
    groups: dict[str, list[SearchResultItem]] = {}

    def add_group(name: str, items: list[SearchResultItem]) -> None:
        if items:
            groups[name] = items

    # Products
    stmt = select(Product).where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern)))
    if scoped_company:
        stmt = stmt.where(Product.company_id == scoped_company)
    prods = db.scalars(stmt.order_by(Product.name.asc(), Product.id.asc()).limit(limit_per_group)).all()
    add_group("Products", [SearchResultItem(entity_type="product", id=str(p.id), title=p.name, subtitle=p.sku, href="/dashboard/products") for p in prods])

    # Categories
    stmt = select(Category).where(or_(Category.name.ilike(pattern), Category.code.ilike(pattern)))
    if scoped_company:
        stmt = stmt.where(Category.company_id == scoped_company)
    cats = db.scalars(stmt.order_by(Category.name.asc(), Category.id.asc()).limit(limit_per_group)).all()
    add_group("Categories", [SearchResultItem(entity_type="category", id=str(c.id), title=c.name, subtitle=c.code, href="/dashboard/categories") for c in cats])

    # Suppliers (hidden from warehouse_staff per RBAC matrix)
    if actor.role != UserRole.WAREHOUSE_STAFF.value:
        stmt = select(Supplier).where(or_(Supplier.name.ilike(pattern), Supplier.code.ilike(pattern)))
        if scoped_company:
            stmt = stmt.where(Supplier.company_id == scoped_company)
        sups = db.scalars(stmt.order_by(Supplier.name.asc(), Supplier.id.asc()).limit(limit_per_group)).all()
        add_group("Suppliers", [SearchResultItem(entity_type="supplier", id=str(s.id), title=s.name, subtitle=s.code, href="/dashboard/suppliers") for s in sups])

    # Customers
    stmt = select(Customer).where(or_(Customer.name.ilike(pattern), Customer.code.ilike(pattern)))
    if scoped_company:
        stmt = stmt.where(Customer.company_id == scoped_company)
    custs = db.scalars(stmt.order_by(Customer.name.asc(), Customer.id.asc()).limit(limit_per_group)).all()
    add_group("Customers", [SearchResultItem(entity_type="customer", id=str(c.id), title=c.name, subtitle=c.code, href="/dashboard/customers") for c in custs])

    # Warehouses
    stmt = select(Warehouse).where(or_(Warehouse.name.ilike(pattern), Warehouse.code.ilike(pattern)))
    if scoped_company:
        stmt = stmt.where(Warehouse.company_id == scoped_company)
    if allowed_wh is not None:
        if not allowed_wh:
            whs = []
        else:
            whs = db.scalars(stmt.where(Warehouse.id.in_(allowed_wh)).order_by(Warehouse.name.asc(), Warehouse.id.asc()).limit(limit_per_group)).all()
    else:
        whs = db.scalars(stmt.order_by(Warehouse.name.asc(), Warehouse.id.asc()).limit(limit_per_group)).all()
    add_group("Warehouses", [SearchResultItem(entity_type="warehouse", id=str(w.id), title=w.name, subtitle=w.code, href="/dashboard/warehouses") for w in whs])

    # Users (authorized roles only; never expose password hashes or tokens)
    if actor.role in {UserRole.SUPERADMIN.value, UserRole.COMPANY_ADMIN.value}:
        stmt = select(User).where(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
        if scoped_company:
            stmt = stmt.where(User.company_id == scoped_company)
        users = db.scalars(stmt.order_by(User.full_name.asc(), User.id.asc()).limit(limit_per_group)).all()
        add_group("Users", [SearchResultItem(entity_type="user", id=str(u.id), title=u.full_name, subtitle=f"{u.role} · {u.email}", href="/dashboard/user-management") for u in users])

    # Purchase Orders
    if actor.role != UserRole.WAREHOUSE_STAFF.value:
        stmt = select(PurchaseOrder).where(PurchaseOrder.po_number.ilike(pattern))
        if scoped_company:
            stmt = stmt.where(PurchaseOrder.company_id == scoped_company)
        if allowed_wh is not None:
            stmt = stmt.where(PurchaseOrder.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
        pos = db.scalars(stmt.order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.asc()).limit(limit_per_group)).all()
        add_group("Purchase Orders", [SearchResultItem(entity_type="purchase_order", id=str(p.id), title=p.po_number, subtitle=p.status, href="/dashboard/purchase-orders") for p in pos])

    # Goods Receipts
    stmt = select(GoodsReceipt).where(GoodsReceipt.receipt_number.ilike(pattern))
    if scoped_company:
        stmt = stmt.where(GoodsReceipt.company_id == scoped_company)
    if allowed_wh is not None:
        stmt = stmt.where(GoodsReceipt.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    grns = db.scalars(stmt.order_by(GoodsReceipt.created_at.desc(), GoodsReceipt.id.asc()).limit(limit_per_group)).all()
    add_group("Goods Receipts", [SearchResultItem(entity_type="goods_receipt", id=str(g.id), title=g.receipt_number, subtitle=g.status, href="/dashboard/purchase-orders") for g in grns])

    # Sales Orders
    stmt = select(SalesOrder).where(SalesOrder.so_number.ilike(pattern))
    if scoped_company:
        stmt = stmt.where(SalesOrder.company_id == scoped_company)
    if allowed_wh is not None:
        stmt = stmt.where(SalesOrder.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    sos = db.scalars(stmt.order_by(SalesOrder.created_at.desc(), SalesOrder.id.asc()).limit(limit_per_group)).all()
    add_group("Sales Orders", [SearchResultItem(entity_type="sales_order", id=str(s.id), title=s.so_number, subtitle=s.status, href="/dashboard/sales-orders") for s in sos])

    # Goods Issues
    stmt = select(GoodsIssue).where(GoodsIssue.issue_number.ilike(pattern))
    if scoped_company:
        stmt = stmt.where(GoodsIssue.company_id == scoped_company)
    if allowed_wh is not None:
        stmt = stmt.where(GoodsIssue.warehouse_id.in_(allowed_wh)) if allowed_wh else stmt.where(False)
    gis = db.scalars(stmt.order_by(GoodsIssue.created_at.desc(), GoodsIssue.id.asc()).limit(limit_per_group)).all()
    add_group("Goods Issues", [SearchResultItem(entity_type="goods_issue", id=str(g.id), title=g.issue_number, subtitle=g.status, href="/dashboard/sales-orders") for g in gis])

    # Stock Transfers
    stmt = select(StockTransfer).where(StockTransfer.transfer_number.ilike(pattern))
    if scoped_company:
        stmt = stmt.where(StockTransfer.company_id == scoped_company)
    if allowed_wh is not None:
        stmt = stmt.where(or_(StockTransfer.source_warehouse_id.in_(allowed_wh), StockTransfer.destination_warehouse_id.in_(allowed_wh))) if allowed_wh else stmt.where(False)
    trs = db.scalars(stmt.order_by(StockTransfer.created_at.desc(), StockTransfer.id.asc()).limit(limit_per_group)).all()
    add_group("Stock Transfers", [SearchResultItem(entity_type="stock_transfer", id=str(t.id), title=t.transfer_number, subtitle=t.status, href="/dashboard/stock-transfers") for t in trs])

    total = sum(len(v) for v in groups.values())
    return GlobalSearchResponse(query=term, groups=groups, total=total)
