import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    PurchaseOrder,
    StockLedgerEntry,
    Supplier,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.purchase_orders import (
    GoodsReceiptCreateIn,
    GoodsReceiptLineIn,
    PurchaseOrderCreateIn,
    PurchaseOrderLineIn,
)
from app.services.purchase_order_service import (
    POError,
    approve_purchase_order,
    create_purchase_order,
    get_incoming_reconciliation,
    post_goods_receipt,
    submit_purchase_order,
)

PG_URL = os.getenv("STOCKPILOT_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="STOCKPILOT_TEST_POSTGRES_URL not set")


def _assert_local_pg(url: str) -> None:
    host = (urlparse(url).hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(f"Refusing to run destructive PG tests against non-local host: {host}")


def _make_alembic_cfg(url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _seed_pg_world(SessionLocal):
    with SessionLocal() as db:
        c1 = Company(code=f"PG1-{uuid.uuid4().hex[:6]}", name="PG Co 1", slug=f"pg1-{uuid.uuid4().hex[:6]}", is_active=True)
        c2 = Company(code=f"PG2-{uuid.uuid4().hex[:6]}", name="PG Co 2", slug=f"pg2-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([c1, c2])
        db.flush()
        wh1 = Warehouse(company_id=c1.id, code="WH1", name="WH1", is_active=True)
        wh2 = Warehouse(company_id=c2.id, code="WH2", name="WH2", is_active=True)
        cat1 = Category(company_id=c1.id, code="CAT1", name="Cat1", is_active=True)
        db.add_all([wh1, wh2, cat1])
        db.flush()
        p1 = Product(company_id=c1.id, category_id=cat1.id, sku="PG-SKU-1", name="Steel", unit_of_measure="Kilogram (kg)", is_active=True)
        s1 = Supplier(company_id=c1.id, code="PGS1", name="PG Supplier", is_active=True)
        s2 = Supplier(company_id=c2.id, code="PGS2", name="Foreign Supplier", is_active=True)
        ca = User(company_id=c1.id, full_name="PG CA", email=f"pgca-{uuid.uuid4().hex[:6]}@test.com", password_hash=hash_password("Pass#1234!"), role=UserRole.COMPANY_ADMIN.value, is_active=True)
        db.add_all([p1, s1, s2, ca])
        db.commit()
        return {"c1": c1.id, "c2": c2.id, "wh1": wh1.id, "wh2": wh2.id, "p1": p1.id, "s1": s1.id, "s2": s2.id, "ca": ca.id}


@pytest.fixture(scope="module")
def pg_session_factory():
    _assert_local_pg(PG_URL)
    cfg = _make_alembic_cfg(PG_URL)
    command.upgrade(cfg, "head")
    engine = create_engine(PG_URL, pool_size=15, max_overflow=10)
    yield sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    engine.dispose()


def test_alembic_0011_roundtrip_and_composite_fk(pg_session_factory):
    cfg = _make_alembic_cfg(PG_URL)
    command.downgrade(cfg, "0010_create_inventory_management")
    command.upgrade(cfg, "head")

    ids = _seed_pg_world(pg_session_factory)
    # Cross-company composite FK (c1 + foreign supplier s2) must be rejected by PostgreSQL
    with pg_session_factory() as db:
        db.add(
            PurchaseOrder(
                company_id=ids["c1"],
                supplier_id=ids["s2"],
                warehouse_id=ids["wh1"],
                po_number="PO-BAD-FK",
                po_date=date.today(),
                currency_code="INR",
                status="DRAFT",
                created_by_id=ids["ca"],
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_concurrent_po_numbering_unique(pg_session_factory):
    ids = _seed_pg_world(pg_session_factory)

    def worker(_i: int) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            po = create_purchase_order(
                db,
                company_id=ids["c1"],
                actor=actor,
                allowed_warehouse_ids=None,
                payload=PurchaseOrderCreateIn(
                    supplier_id=ids["s1"],
                    warehouse_id=ids["wh1"],
                    po_date=date.today(),
                    currency_code="INR",
                    lines=[PurchaseOrderLineIn(product_id=ids["p1"], ordered_qty="1", unit_price="10")],
                ),
            )
            return po.po_number

    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = list(pool.map(worker, range(10)))

    assert len(set(numbers)) == 10
    assert sorted(numbers) == [f"PO-{i:06d}" for i in range(1, 11)]


def test_concurrent_goods_receipts_and_idempotency(pg_session_factory):
    ids = _seed_pg_world(pg_session_factory)

    with pg_session_factory() as db:
        actor = db.get(User, ids["ca"])
        po = create_purchase_order(
            db,
            company_id=ids["c1"],
            actor=actor,
            allowed_warehouse_ids=None,
            payload=PurchaseOrderCreateIn(
                supplier_id=ids["s1"],
                warehouse_id=ids["wh1"],
                po_date=date.today(),
                currency_code="INR",
                lines=[PurchaseOrderLineIn(product_id=ids["p1"], ordered_qty="10.0000", unit_price="50.00")],
            ),
        )
        submit_purchase_order(db, po_id=po.id, actor=actor, company_id=ids["c1"], allowed_warehouse_ids=None)
        approve_purchase_order(db, po_id=po.id, actor=actor, company_id=ids["c1"])
        po_id = po.id
        line_id = po.lines[0].id

    # 5 threads racing to receive 4.0000 each from 10.0000 ordered: exactly 2 succeed, 3 fail cleanly
    def receive_worker(_i: int) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            try:
                gr = post_goods_receipt(
                    db,
                    po_id=po_id,
                    actor=actor,
                    company_id=ids["c1"],
                    allowed_warehouse_ids=None,
                    payload=GoodsReceiptCreateIn(
                        lines=[GoodsReceiptLineIn(purchase_order_line_id=line_id, accepted_qty="4.0000", rejected_qty="0")]
                    ),
                )
                return f"OK:{gr.receipt_number}"
            except POError as exc:
                return f"ERR:{exc.status_code}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(receive_worker, range(5)))

    assert sum(1 for r in results if r.startswith("OK:")) == 2
    assert sum(1 for r in results if r == "ERR:409") == 3

    # Verify duplicate Idempotency-Key burst (4 threads) on remaining 2.0000 applies exactly once
    idem_key = f"pg-idem-{uuid.uuid4().hex}"

    def idem_worker(_i: int) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            gr = post_goods_receipt(
                db,
                po_id=po_id,
                actor=actor,
                company_id=ids["c1"],
                allowed_warehouse_ids=None,
                header_idempotency_key=idem_key,
                payload=GoodsReceiptCreateIn(
                    lines=[GoodsReceiptLineIn(purchase_order_line_id=line_id, accepted_qty="2.0000", rejected_qty="0")]
                ),
            )
            return gr.receipt_number

    with ThreadPoolExecutor(max_workers=4) as pool:
        idem_results = list(pool.map(idem_worker, range(4)))

    assert len(set(idem_results)) == 1

    with pg_session_factory() as db:
        bal = db.scalar(select(InventoryBalance).where(InventoryBalance.company_id == ids["c1"], InventoryBalance.product_id == ids["p1"]))
        assert Decimal(bal.on_hand_qty) == Decimal("10.0000")
        assert Decimal(bal.incoming_qty) == Decimal("0.0000")
        ledger_sum = sum(
            Decimal(e.quantity_delta)
            for e in db.scalars(select(StockLedgerEntry).where(StockLedgerEntry.company_id == ids["c1"], StockLedgerEntry.product_id == ids["p1"])).all()
        )
        assert ledger_sum == Decimal("10.0000")
        recon = get_incoming_reconciliation(db, company_id=ids["c1"])
        assert recon.mismatched_count == 0
