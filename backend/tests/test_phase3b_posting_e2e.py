import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    BinStockAllocation,
    Category,
    Company,
    Customer,
    InventoryBalance,
    InventoryBatch,
    InventorySerial,
    Product,
    Supplier,
    User,
    UserRole,
    Warehouse,
    WarehouseBin,
    WarehouseZone,
)


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _seed(db: Session):
    pw = hash_password("Pass123!@#")
    c = Company(id=uuid.uuid4(), code="E2E-C", name="E2E Co", slug="e2e-c", is_active=True)
    db.add(c)
    db.flush()
    ca = User(id=uuid.uuid4(), email="e2e.ca@example.com", full_name="E2E Admin", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c.id, is_active=True)
    w1 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="E2E-W1", name="Source WH", is_active=True)
    w2 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="E2E-W2", name="Dest WH", is_active=True)
    cat = Category(id=uuid.uuid4(), company_id=c.id, code="E2E-CAT", name="Cat", is_active=True)
    sup = Supplier(id=uuid.uuid4(), company_id=c.id, code="E2E-SUP", name="Sup", is_active=True)
    cus = Customer(id=uuid.uuid4(), company_id=c.id, code="E2E-CUS", name="Cus", is_active=True)
    db.add_all([ca, w1, w2, cat, sup, cus])
    db.flush()
    prod = Product(
        id=uuid.uuid4(),
        company_id=c.id,
        category_id=cat.id,
        sku="E2E-TRK",
        name="Tracked Unit",
        unit_of_measure="pcs",
        track_batches=True,
        track_serials=True,
        track_expiry=True,
        is_active=True,
    )
    z1 = WarehouseZone(id=uuid.uuid4(), company_id=c.id, warehouse_id=w1.id, code="Z1", name="Zone 1", is_active=True)
    z2 = WarehouseZone(id=uuid.uuid4(), company_id=c.id, warehouse_id=w2.id, code="Z2", name="Zone 2", is_active=True)
    db.add_all([prod, z1, z2])
    db.flush()
    b1 = WarehouseBin(id=uuid.uuid4(), company_id=c.id, warehouse_id=w1.id, zone_id=z1.id, code="BIN-S1", name="Src Bin 1", is_active=True)
    b2 = WarehouseBin(id=uuid.uuid4(), company_id=c.id, warehouse_id=w2.id, zone_id=z2.id, code="BIN-D1", name="Dst Bin 1", is_active=True)
    db.add_all([b1, b2])
    db.commit()
    return c, ca, w1, w2, sup, cus, prod, b1, b2


def test_all_six_posting_endpoints_tracking_and_bin_e2e(client: TestClient, test_db_session: Session):
    db = test_db_session
    c, ca, w1, w2, sup, cus, prod, b1, b2 = _seed(db)
    headers = _login(client, ca.email)
    today = date.today()
    exp_date = (today + timedelta(days=90)).isoformat()

    # 1. PO -> Goods Receipt with batch, expiry, serials, and destination bin
    po = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(sup.id),
            "warehouse_id": str(w1.id),
            "po_date": today.isoformat(),
            "lines": [{"product_id": str(prod.id), "ordered_qty": "4", "unit_price": "100.00"}],
        },
        headers=headers,
    ).json()
    client.post(f"/api/v1/purchase-orders/{po['id']}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po['id']}/approve", headers=headers)

    grn_resp = client.post(
        f"/api/v1/purchase-orders/{po['id']}/receipts",
        json={
            "receipt_date": today.isoformat(),
            "lines": [
                {
                    "purchase_order_line_id": po["lines"][0]["id"],
                    "accepted_qty": "4",
                    "rejected_qty": "0",
                    "batch_number": "LOT-E2E-1",
                    "expiry_date": exp_date,
                    "serial_numbers": ["SN-1", "SN-2", "SN-3", "SN-4"],
                    "bin_id": str(b1.id),
                }
            ],
        },
        headers=headers,
    )
    assert grn_resp.status_code == 201, grn_resp.text
    grn = grn_resp.json()

    # Verify batch, serials, and bin allocation reconciled with warehouse balance (4)
    batch_w1 = db.execute(select(InventoryBatch).where(InventoryBatch.warehouse_id == w1.id, InventoryBatch.batch_number == "LOT-E2E-1")).scalar_one()
    assert Decimal(batch_w1.quantity_on_hand) == Decimal("4.0000")
    bin_w1 = db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b1.id, BinStockAllocation.product_id == prod.id)).scalar_one()
    assert Decimal(bin_w1.quantity) == Decimal("4.0000")
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-1")).scalar_one().status == "AVAILABLE"

    # Rollback test: duplicate serial on a second receipt must fail 409 AND NOT increase balance/bin
    po2 = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(sup.id),
            "warehouse_id": str(w1.id),
            "po_date": today.isoformat(),
            "lines": [{"product_id": str(prod.id), "ordered_qty": "1", "unit_price": "100.00"}],
        },
        headers=headers,
    ).json()
    client.post(f"/api/v1/purchase-orders/{po2['id']}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po2['id']}/approve", headers=headers)
    dup_resp = client.post(
        f"/api/v1/purchase-orders/{po2['id']}/receipts",
        json={
            "receipt_date": today.isoformat(),
            "lines": [
                {
                    "purchase_order_line_id": po2["lines"][0]["id"],
                    "accepted_qty": "1",
                    "rejected_qty": "0",
                    "batch_number": "LOT-E2E-1",
                    "serial_numbers": ["SN-1"],
                    "bin_id": str(b1.id),
                }
            ],
        },
        headers=headers,
    )
    assert dup_resp.status_code == 409
    db.expire_all()
    assert Decimal(db.execute(select(InventoryBalance).where(InventoryBalance.warehouse_id == w1.id, InventoryBalance.product_id == prod.id)).scalar_one().on_hand_qty) == Decimal("4.0000")
    assert Decimal(db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b1.id, BinStockAllocation.product_id == prod.id)).scalar_one().quantity) == Decimal("4.0000")

    # 2. Purchase Return of 1 unit (SN-4) from WH1/BIN-S1/LOT-E2E-1
    pr_create = client.post(
        "/api/v1/returns/purchase",
        json={
            "goods_receipt_id": grn["id"],
            "reason": "Defective unit",
            "lines": [
                {
                    "goods_receipt_line_id": grn["lines"][0]["id"],
                    "quantity": "1",
                    "batch_number": "LOT-E2E-1",
                    "serial_numbers": ["SN-4"],
                    "bin_id": str(b1.id),
                }
            ],
        },
        headers=headers,
    )
    assert pr_create.status_code == 201, pr_create.text
    pr_post = client.post(f"/api/v1/returns/purchase/{pr_create.json()['id']}/post", headers=headers)
    assert pr_post.status_code == 200, pr_post.text
    db.expire_all()
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-4")).scalar_one().status == "RETURNED"
    assert Decimal(db.execute(select(InventoryBatch).where(InventoryBatch.warehouse_id == w1.id, InventoryBatch.batch_number == "LOT-E2E-1")).scalar_one().quantity_on_hand) == Decimal("3.0000")
    assert Decimal(db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b1.id, BinStockAllocation.product_id == prod.id)).scalar_one().quantity) == Decimal("3.0000")

    # 3. Stock Transfer Dispatch (1 unit, SN-3) -> IN_TRANSIT -> Receive at WH2/BIN-D1 (auto-recovers batch & serial!)
    tr_resp = client.post(
        "/api/v1/stock-transfers",
        json={
            "source_warehouse_id": str(w1.id),
            "destination_warehouse_id": str(w2.id),
            "transfer_date": today.isoformat(),
            "lines": [{"product_id": str(prod.id), "requested_qty": "1"}],
        },
        headers=headers,
    )
    assert tr_resp.status_code == 201, tr_resp.text
    tr = tr_resp.json()
    client.post(f"/api/v1/stock-transfers/{tr['id']}/submit", headers=headers)
    client.post(f"/api/v1/stock-transfers/{tr['id']}/approve", headers=headers)
    disp = client.post(
        f"/api/v1/stock-transfers/{tr['id']}/dispatch",
        json={
            "lines": [
                {
                    "transfer_line_id": tr["lines"][0]["id"],
                    "dispatched_qty": "1",
                    "batch_number": "LOT-E2E-1",
                    "serial_numbers": ["SN-3"],
                    "source_bin_id": str(b1.id),
                }
            ]
        },
        headers=headers,
    )
    assert disp.status_code == 201, disp.text
    db.expire_all()
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-3")).scalar_one().status == "IN_TRANSIT"

    rec = client.post(
        f"/api/v1/stock-transfers/{tr['id']}/receipts",
        json={
            "lines": [
                {
                    "transfer_line_id": tr["lines"][0]["id"],
                    "accepted_qty": "1",
                    "rejected_qty": "0",
                    "destination_bin_id": str(b2.id),
                }
            ]
        },
        headers=headers,
    )
    assert rec.status_code == 201, rec.text
    db.expire_all()
    sn3 = db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-3")).scalar_one()
    assert sn3.status == "AVAILABLE" and sn3.warehouse_id == w2.id
    dst_batch = db.execute(select(InventoryBatch).where(InventoryBatch.warehouse_id == w2.id, InventoryBatch.batch_number == "LOT-E2E-1")).scalar_one()
    assert Decimal(dst_batch.quantity_on_hand) == Decimal("1.0000")
    assert dst_batch.expiry_date.isoformat() == exp_date
    assert Decimal(db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b2.id, BinStockAllocation.product_id == prod.id)).scalar_one().quantity) == Decimal("1.0000")

    # 4. Sales Order -> Goods Issue 2 units (SN-1, SN-2) from WH1/BIN-S1 via FEFO
    so = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": str(cus.id),
            "warehouse_id": str(w1.id),
            "order_date": today.isoformat(),
            "lines": [{"product_id": str(prod.id), "ordered_qty": "2", "unit_price": "150.00"}],
        },
        headers=headers,
    ).json()
    client.post(f"/api/v1/sales-orders/{so['id']}/submit", headers=headers)
    client.post(f"/api/v1/sales-orders/{so['id']}/approve", json={}, headers=headers)
    gi_resp = client.post(
        f"/api/v1/sales-orders/{so['id']}/goods-issues",
        json={
            "lines": [
                {
                    "sales_order_line_id": so["lines"][0]["id"],
                    "issued_qty": "2",
                    "serial_numbers": ["SN-1", "SN-2"],
                    "bin_id": str(b1.id),
                }
            ]
        },
        headers=headers,
    )
    assert gi_resp.status_code == 201, gi_resp.text
    gi = gi_resp.json()
    db.expire_all()
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-1")).scalar_one().status == "ISSUED"
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-2")).scalar_one().status == "ISSUED"
    assert Decimal(db.execute(select(InventoryBatch).where(InventoryBatch.warehouse_id == w1.id, InventoryBatch.batch_number == "LOT-E2E-1")).scalar_one().quantity_on_hand) == Decimal("0.0000")
    assert Decimal(db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b1.id, BinStockAllocation.product_id == prod.id)).scalar_one().quantity) == Decimal("0.0000")

    # 5. Sales Return: SN-1 accepted (AVAILABLE in WH1/BIN-S1/LOT-E2E-1), SN-2 damaged (DAMAGED)
    sr_create = client.post(
        "/api/v1/returns/sales",
        json={
            "goods_issue_id": gi["id"],
            "reason": "Customer return",
            "lines": [
                {
                    "goods_issue_line_id": gi["lines"][0]["id"],
                    "accepted_qty": "1",
                    "rejected_qty": "1",
                    "serial_numbers": ["SN-1"],
                    "damaged_serial_numbers": ["SN-2"],
                    "bin_id": str(b1.id),
                }
            ],
        },
        headers=headers,
    )
    assert sr_create.status_code == 201, sr_create.text
    sr_post = client.post(f"/api/v1/returns/sales/{sr_create.json()['id']}/post", headers=headers)
    assert sr_post.status_code == 200, sr_post.text
    db.expire_all()
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-1")).scalar_one().status == "AVAILABLE"
    assert db.execute(select(InventorySerial).where(InventorySerial.serial_number == "SN-2")).scalar_one().status == "DAMAGED"
    assert Decimal(db.execute(select(InventoryBatch).where(InventoryBatch.warehouse_id == w1.id, InventoryBatch.batch_number == "LOT-E2E-1")).scalar_one().quantity_on_hand) == Decimal("1.0000")
    assert Decimal(db.execute(select(BinStockAllocation).where(BinStockAllocation.bin_id == b1.id, BinStockAllocation.product_id == prod.id)).scalar_one().quantity) == Decimal("1.0000")
