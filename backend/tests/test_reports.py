from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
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
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.report_service import sanitize_csv_cell


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def _seed_reports_data(db: Session) -> dict:
    today = datetime.now(timezone.utc).date()
    prev_month_dt = datetime.now(timezone.utc) - timedelta(days=40)
    now_dt = datetime.now(timezone.utc)

    c1 = Company(code="RP-C1", name="Report Co One", slug="rp-c1", is_active=True)
    c2 = Company(code="RP-C2", name="Report Co Two", slug="rp-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    wh1 = Warehouse(company_id=c1.id, code="W1", name="Main Warehouse", is_active=True)
    wh2 = Warehouse(company_id=c1.id, code="W2", name="East Warehouse", is_active=True)
    wh_other = Warehouse(company_id=c2.id, code="O1", name="Other Co WH", is_active=True)
    cat1 = Category(company_id=c1.id, code="HW", name="Hardware", is_active=True)
    cat2 = Category(company_id=c2.id, code="OH", name="Other Cat", is_active=True)
    db.add_all([wh1, wh2, wh_other, cat1, cat2])
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat1.id, sku="SKU-BOLT", name="=SUM(A1) Bolt", unit_of_measure="Piece (pcs)", is_active=True)
    p2 = Product(company_id=c1.id, category_id=cat1.id, sku="SKU-NUT", name="Steel Nut", unit_of_measure="Piece (pcs)", is_active=True)
    p_other = Product(company_id=c2.id, category_id=cat2.id, sku="SKU-O1", name="Other Item", unit_of_measure="Piece (pcs)", is_active=True)
    db.add_all([p1, p2, p_other])
    db.flush()

    sup1 = Supplier(company_id=c1.id, code="S1", name="Acme Supply", is_active=True)
    cust1 = Customer(company_id=c1.id, code="CU1", name="Beta Corp", is_active=True)
    db.add_all([sup1, cust1])
    db.flush()

    pw = "StrongPass#123!"
    h = hash_password(pw)
    sa = User(company_id=None, full_name="Super Admin", email="rp.sa@test.com", password_hash=h, role=UserRole.SUPERADMIN.value, is_active=True)
    ca = User(company_id=c1.id, full_name="Company Admin", email="rp.ca@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    mgr1 = User(company_id=c1.id, full_name="WH1 Manager", email="rp.mgr1@test.com", password_hash=h, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    st2 = User(company_id=c1.id, full_name="WH2 Staff", email="rp.st2@test.com", password_hash=h, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    db.add_all([sa, ca, mgr1, st2])
    db.flush()

    db.add_all([
        UserWarehouseAssignment(user_id=mgr1.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=st2.id, warehouse_id=wh2.id),
    ])

    # Balances:
    # WH1: p1 = 15 (threshold 20 -> LOW_STOCK), p2 = 0 (threshold 5 -> OUT_OF_STOCK)
    # WH2: p1 = 50 (threshold 10 -> IN_STOCK)
    # Other Co: p_other = 999
    db.add_all([
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=Decimal("15.0000"), reserved_qty=Decimal("3.0000"), incoming_qty=Decimal("10.0000"), low_stock_threshold=Decimal("20.0000")),
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p2.id, on_hand_qty=Decimal("0.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000"), low_stock_threshold=Decimal("5.0000")),
        InventoryBalance(company_id=c1.id, warehouse_id=wh2.id, product_id=p1.id, on_hand_qty=Decimal("50.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000"), low_stock_threshold=Decimal("10.0000")),
        InventoryBalance(company_id=c2.id, warehouse_id=wh_other.id, product_id=p_other.id, on_hand_qty=Decimal("999.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000"), low_stock_threshold=Decimal("0.0000")),
    ])

    # Stock ledger for WH1 / p1:
    # Opening before period: +20
    # In period: +10 (receipt), -15 (issue) -> closing = 20 + 10 - 15 = 15
    db.add_all([
        StockLedgerEntry(
            company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id,
            movement_type="OPENING_STOCK", quantity_delta=Decimal("20.0000"),
            previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("20.0000"),
            previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"),
            reference_type="opening_stock", transaction_date=prev_month_dt,
            created_by_id=ca.id, created_at=prev_month_dt,
        ),
        StockLedgerEntry(
            company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id,
            movement_type="PURCHASE_RECEIPT", quantity_delta=Decimal("10.0000"),
            previous_on_hand=Decimal("20.0000"), new_on_hand=Decimal("30.0000"),
            previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"),
            reference_type="goods_receipt", transaction_date=now_dt,
            created_by_id=ca.id, created_at=now_dt,
        ),
        StockLedgerEntry(
            company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id,
            movement_type="SALES_ISSUE", quantity_delta=Decimal("-15.0000"),
            previous_on_hand=Decimal("30.0000"), new_on_hand=Decimal("15.0000"),
            previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"),
            reference_type="goods_issue", transaction_date=now_dt,
            created_by_id=ca.id, created_at=now_dt,
        ),
    ])

    # Purchase Orders in TWO different currencies (INR and USD) to prove separation!
    po_inr = PurchaseOrder(
        company_id=c1.id, supplier_id=sup1.id, warehouse_id=wh1.id,
        po_number="PO-000001", po_date=today, currency_code="INR",
        status="PARTIALLY_RECEIVED", subtotal_amount=Decimal("2000.00"),
        discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), grand_total=Decimal("2000.00"),
        created_by_id=ca.id,
    )
    po_usd = PurchaseOrder(
        company_id=c1.id, supplier_id=sup1.id, warehouse_id=wh2.id,
        po_number="PO-000002", po_date=today, currency_code="USD",
        status="APPROVED", subtotal_amount=Decimal("100.00"),
        discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), grand_total=Decimal("100.00"),
        created_by_id=ca.id,
    )
    po_cancel = PurchaseOrder(
        company_id=c1.id, supplier_id=sup1.id, warehouse_id=wh1.id,
        po_number="PO-000003", po_date=today, currency_code="INR",
        status="CANCELLED", subtotal_amount=Decimal("500.00"),
        discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), grand_total=Decimal("500.00"),
        created_by_id=ca.id,
    )
    db.add_all([po_inr, po_usd, po_cancel])
    db.flush()

    pol1 = PurchaseOrderLine(
        company_id=c1.id, purchase_order_id=po_inr.id, product_id=p1.id, line_number=1, uom="Piece (pcs)",
        ordered_qty=Decimal("20.0000"), unit_price=Decimal("100.000000"),
        line_subtotal=Decimal("2000.00"), tax_amount=Decimal("0.00"), line_total=Decimal("2000.00"),
        received_accepted_qty=Decimal("10.0000"), received_rejected_qty=Decimal("2.0000"),
    )
    pol2 = PurchaseOrderLine(
        company_id=c1.id, purchase_order_id=po_usd.id, product_id=p1.id, line_number=1, uom="Piece (pcs)",
        ordered_qty=Decimal("10.0000"), unit_price=Decimal("10.000000"),
        line_subtotal=Decimal("100.00"), tax_amount=Decimal("0.00"), line_total=Decimal("100.00"),
        received_accepted_qty=Decimal("0.0000"), received_rejected_qty=Decimal("0.0000"),
    )
    db.add_all([pol1, pol2])
    db.flush()

    gr = GoodsReceipt(
        company_id=c1.id, purchase_order_id=po_inr.id, warehouse_id=wh1.id,
        receipt_number="GRN-000001", receipt_date=now_dt, status="POSTED", received_by_id=ca.id,
    )
    db.add(gr)
    db.flush()
    db.add(GoodsReceiptLine(
        company_id=c1.id, goods_receipt_id=gr.id, purchase_order_id=po_inr.id,
        purchase_order_line_id=pol1.id, product_id=p1.id,
        accepted_qty=Decimal("10.0000"), rejected_qty=Decimal("2.0000"), rejection_reason="Damaged",
    ))

    # Sales Orders: 1 partially fulfilled, 1 DRAFT (excluded from revenue!), 1 CANCELLED (excluded!)
    so_active = SalesOrder(
        company_id=c1.id, customer_id=cust1.id, warehouse_id=wh1.id,
        so_number="SO-000001", order_date=today, currency_code="INR",
        status="PARTIALLY_FULFILLED", subtotal_amount=Decimal("3000.00"),
        discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), grand_total=Decimal("3000.00"),
        created_by_id=ca.id,
    )
    so_draft = SalesOrder(
        company_id=c1.id, customer_id=cust1.id, warehouse_id=wh1.id,
        so_number="SO-000002", order_date=today, currency_code="INR",
        status="DRAFT", subtotal_amount=Decimal("9999.00"),
        discount_amount=Decimal("0.00"), tax_amount=Decimal("0.00"), grand_total=Decimal("9999.00"),
        created_by_id=ca.id,
    )
    db.add_all([so_active, so_draft])
    db.flush()

    sol1 = SalesOrderLine(
        company_id=c1.id, sales_order_id=so_active.id, product_id=p1.id, line_number=1, uom="Piece (pcs)",
        ordered_qty=Decimal("20.0000"), fulfilled_qty=Decimal("15.0000"), unit_price=Decimal("150.000000"),
        line_subtotal=Decimal("3000.00"), tax_amount=Decimal("0.00"), line_total=Decimal("3000.00"),
    )
    sol2 = SalesOrderLine(
        company_id=c1.id, sales_order_id=so_draft.id, product_id=p1.id, line_number=1, uom="Piece (pcs)",
        ordered_qty=Decimal("10.0000"), fulfilled_qty=Decimal("0.0000"), unit_price=Decimal("999.900000"),
        line_subtotal=Decimal("9999.00"), tax_amount=Decimal("0.00"), line_total=Decimal("9999.00"),
    )
    db.add_all([sol1, sol2])
    db.flush()

    gi = GoodsIssue(
        company_id=c1.id, sales_order_id=so_active.id, warehouse_id=wh1.id,
        issue_number="GI-000001", issue_date=now_dt, status="POSTED", issued_by_id=ca.id,
    )
    db.add(gi)
    db.flush()
    db.add(GoodsIssueLine(
        company_id=c1.id, goods_issue_id=gi.id, sales_order_id=so_active.id,
        sales_order_line_id=sol1.id, product_id=p1.id, issued_qty=Decimal("15.0000"),
    ))

    # Stock Transfer: dispatched 10, accepted 4, rejected 2 -> remaining in transit = 4
    tr = StockTransfer(
        company_id=c1.id, source_warehouse_id=wh1.id, destination_warehouse_id=wh2.id,
        transfer_number="TR-000001", transfer_date=today, status="PARTIALLY_RECEIVED",
        created_by_id=ca.id, dispatched_at=now_dt,
    )
    db.add(tr)
    db.flush()
    trl = StockTransferLine(
        company_id=c1.id, transfer_id=tr.id, product_id=p1.id, line_number=1, uom="Piece (pcs)",
        requested_qty=Decimal("10.0000"), approved_qty=Decimal("10.0000"),
        dispatched_qty=Decimal("10.0000"), received_accepted_qty=Decimal("4.0000"),
        received_rejected_qty=Decimal("2.0000"),
    )
    db.add(trl)
    db.flush()

    disp = StockTransferDispatch(
        company_id=c1.id, transfer_id=tr.id, dispatch_number="TRD-000001",
        dispatch_date=now_dt, dispatched_by_id=mgr1.id,
    )
    rec = StockTransferReceipt(
        company_id=c1.id, transfer_id=tr.id, destination_warehouse_id=wh2.id,
        receipt_number="TRR-000001", receipt_date=now_dt, received_by_id=st2.id,
    )
    db.add_all([disp, rec])
    db.flush()
    db.add_all([
        StockTransferDispatchLine(company_id=c1.id, dispatch_id=disp.id, transfer_id=tr.id, transfer_line_id=trl.id, product_id=p1.id, dispatched_qty=Decimal("10.0000")),
        StockTransferReceiptLine(company_id=c1.id, receipt_id=rec.id, transfer_id=tr.id, transfer_line_id=trl.id, product_id=p1.id, accepted_qty=Decimal("4.0000"), rejected_qty=Decimal("2.0000"), rejection_reason="Crushed"),
    ])

    db.commit()
    return {"pw": pw, "c1": c1, "c2": c2, "wh1": wh1, "wh2": wh2, "wh_other": wh_other, "p1": p1, "p2": p2, "sa": sa, "ca": ca, "mgr1": mgr1, "st2": st2, "today": today}


def test_csv_formula_injection_sanitization():
    assert sanitize_csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert sanitize_csv_cell("+cmd|'/C calc'!A0") == "'+cmd|'/C calc'!A0"
    assert sanitize_csv_cell("@evil") == "'@evil"
    assert sanitize_csv_cell("-cmd") == "'-cmd"
    assert sanitize_csv_cell("-15.0000") == "-15.0000"
    assert sanitize_csv_cell("123.4500") == "123.4500"
    assert sanitize_csv_cell("Normal Product") == "Normal Product"


def test_reports_auth_isolation_calculations_and_exports(client: TestClient, test_db_session: Session):
    # Unauthenticated access rejected
    assert client.get("/api/v1/reports/overview").status_code == 401

    w = _seed_reports_data(test_db_session)
    date_from = (w["today"] - timedelta(days=5)).isoformat()
    date_to = (w["today"] + timedelta(days=1)).isoformat()

    # Login as Company Admin (C1)
    csrf_ca = _login(client, w["ca"].email, w["pw"])

    # Invalid date range rejected
    assert client.get(
        "/api/v1/reports/overview",
        params={"date_from": date_to, "date_to": date_from},
    ).status_code == 422

    # Inventory Summary: 2 active products (no double-count even though p1 is in 2 WHs!),
    # on-hand = 15 + 0 + 50 = 65, reserved = 3, available = 62, incoming = 10, low = 1, oos = 1
    inv = client.get("/api/v1/reports/inventory/summary")
    assert inv.status_code == 200, inv.text
    inv_j = inv.json()
    assert inv_j["total_active_products"] == 2
    assert inv_j["total_warehouses"] == 2
    assert inv_j["total_on_hand_qty"] == "65.0000"
    assert inv_j["total_reserved_qty"] == "3.0000"
    assert inv_j["total_available_qty"] == "62.0000"
    assert inv_j["total_incoming_qty"] == "10.0000"
    assert inv_j["low_stock_count"] == 1
    assert inv_j["out_of_stock_count"] == 1
    assert inv_j["valuation_available"] is False
    assert inv_j["total_inventory_value"] is None

    # Low Stock Report distinguishes LOW_STOCK vs OUT_OF_STOCK
    ls = client.get("/api/v1/reports/inventory/low-stock").json()
    assert ls["total"] == 2
    by_sku = {i["sku"]: i for i in ls["items"]}
    assert by_sku["SKU-NUT"]["stock_status"] == "OUT_OF_STOCK"
    assert by_sku["SKU-BOLT"]["stock_status"] == "LOW_STOCK"

    # Stock Movement Report: opening=20, in=10, out=15, closing=15
    mov = client.get(
        "/api/v1/reports/inventory/movements",
        params={"warehouse_id": str(w["wh1"].id), "product_id": str(w["p1"].id), "date_from": date_from, "date_to": date_to},
    )
    assert mov.status_code == 200, mov.text
    mov_j = mov.json()
    assert mov_j["opening_balance"] == "20.0000"
    assert mov_j["total_incoming_qty"] == "10.0000"
    assert mov_j["total_outgoing_qty"] == "15.0000"
    assert mov_j["closing_balance"] == "15.0000"

    # Purchase Summary: separates INR and USD; excludes cancelled from ordered value
    ps = client.get("/api/v1/reports/purchases/summary", params={"date_from": date_from, "date_to": date_to}).json()
    assert ps["total_purchase_orders"] == 3
    assert ps["cancelled_orders"] == 1
    assert ps["ordered_values_by_currency"] == [
        {"currency_code": "INR", "amount": "2000.00"},
        {"currency_code": "USD", "amount": "100.00"},
    ]
    assert ps["accepted_receipt_values_by_currency"] == [
        {"currency_code": "INR", "amount": "1000.00"},
    ]
    assert ps["total_received_accepted_qty"] == "10.0000"
    assert ps["total_rejected_qty"] == "2.0000"

    # Sales Summary: DRAFT order (9999.00) MUST NOT be included in ordered or fulfilled value!
    ss = client.get("/api/v1/reports/sales/summary", params={"date_from": date_from, "date_to": date_to}).json()
    assert ss["total_sales_orders"] == 2
    assert ss["draft_orders"] == 1
    assert ss["ordered_values_by_currency"] == [{"currency_code": "INR", "amount": "3000.00"}]
    assert ss["fulfilled_values_by_currency"] == [{"currency_code": "INR", "amount": "2250.00"}]
    assert ss["total_fulfilled_qty"] == "15.0000"

    # Transfer Summary & In-Transit: 10 - 4 - 2 = 4 in transit
    ts = client.get("/api/v1/reports/transfers/summary", params={"date_from": date_from, "date_to": date_to}).json()
    assert ts["total_dispatched_qty"] == "10.0000"
    assert ts["total_accepted_received_qty"] == "4.0000"
    assert ts["total_rejected_qty"] == "2.0000"
    assert ts["outstanding_in_transit_qty"] == "4.0000"

    it = client.get("/api/v1/reports/transfers/in-transit").json()
    assert it["total"] == 1
    assert it["items"][0]["remaining_in_transit_qty"] == "4.0000"

    hist = client.get("/api/v1/reports/transfers/history", params={"date_from": date_from, "date_to": date_to}).json()
    assert hist["total"] == 2

    # Stock Valuation honestly unavailable
    val = client.get("/api/v1/reports/valuation").json()
    assert val["available"] is False
    assert val["total_valuation"] is None
    assert len(val["required_costing_data"]) >= 3

    # Operational Overview works
    ov = client.get("/api/v1/reports/overview", params={"date_from": date_from, "date_to": date_to}).json()
    assert ov["total_on_hand_qty"] == "65.0000"
    assert ov["open_purchase_orders"] == 2
    assert ov["outstanding_sales_orders"] == 1
    assert ov["transfers_in_transit_count"] == 1

    # CSV export neutralizes formula injection on product name "=SUM(A1) Bolt"
    csv_resp = client.get("/api/v1/reports/inventory/current-stock", params={"export": "csv"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "'=SUM(A1) Bolt" in csv_resp.text
    assert "15.0000" in csv_resp.text
    _logout(client, csrf_ca)

    # Warehouse Manager assigned ONLY to WH1:
    # - Cannot explicitly request WH2 (403)
    # - Inventory totals include ONLY WH1 (on_hand = 15, not 65!)
    csrf_mgr = _login(client, w["mgr1"].email, w["pw"])
    assert client.get("/api/v1/reports/inventory/summary", params={"warehouse_id": str(w["wh2"].id)}).status_code == 403
    mgr_inv = client.get("/api/v1/reports/inventory/summary").json()
    assert mgr_inv["total_on_hand_qty"] == "15.0000"
    assert mgr_inv["total_warehouses"] == 1
    _logout(client, csrf_mgr)

    # Super Admin can see all companies (65 + 999 = 1064) or filter to C2 (999)
    csrf_sa = _login(client, w["sa"].email, w["pw"])
    sa_all = client.get("/api/v1/reports/inventory/summary").json()
    assert sa_all["total_on_hand_qty"] == "1064.0000"
    sa_c2 = client.get("/api/v1/reports/inventory/summary", params={"company_id": str(w["c2"].id)}).json()
    assert sa_c2["total_on_hand_qty"] == "999.0000"
    _logout(client, csrf_sa)
