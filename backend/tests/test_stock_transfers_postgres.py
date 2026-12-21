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
    StockLedgerEntry,
    StockTransfer,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.stock_transfers import (
    StockTransferCreateIn,
    StockTransferLineIn,
    TransferApproveIn,
    TransferDispatchIn,
    TransferDispatchLineIn,
    TransferReceiptIn,
    TransferReceiptLineIn,
)
from app.services.stock_transfer_service import (
    TransferError,
    approve_transfer,
    create_transfer,
    dispatch_transfer,
    receive_transfer,
    submit_transfer,
)

PG_URL = os.getenv("STOCKPILOT_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="STOCKPILOT_TEST_POSTGRES_URL not set")


def _assert_local(url: str) -> None:
    if (urlparse(url).hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Refusing non-local PG test run")


def _cfg(url: str) -> Config:
    b = Path(__file__).resolve().parents[1]
    c = Config(str(b / "alembic.ini"))
    c.set_main_option("script_location", str(b / "alembic"))
    c.set_main_option("sqlalchemy.url", url)
    return c


def _seed_pg(SF):
    with SF() as db:
        c = Company(code=f"TP-{uuid.uuid4().hex[:6]}", name="TP Co", slug=f"tp-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add(c)
        db.flush()
        wh1 = Warehouse(company_id=c.id, code="SRC", name="SRC", is_active=True)
        wh2 = Warehouse(company_id=c.id, code="DST", name="DST", is_active=True)
        cat = Category(company_id=c.id, code="CT", name="Cat", is_active=True)
        db.add_all([wh1, wh2, cat])
        db.flush()
        p = Product(company_id=c.id, category_id=cat.id, sku="TP-SKU", name="Item", unit_of_measure="Piece (pcs)", is_active=True)
        u = User(company_id=c.id, full_name="CA", email=f"tp-{uuid.uuid4().hex[:6]}@test.com", password_hash=hash_password("Pass#1234!"), role=UserRole.COMPANY_ADMIN.value, is_active=True)
        db.add_all([p, u])
        db.flush()
        db.add(InventoryBalance(company_id=c.id, warehouse_id=wh1.id, product_id=p.id, on_hand_qty=Decimal("10.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")))
        db.commit()
        return {"c": c.id, "wh1": wh1.id, "wh2": wh2.id, "p": p.id, "u": u.id}


@pytest.fixture(scope="module")
def pg_sf():
    _assert_local(PG_URL)
    command.upgrade(_cfg(PG_URL), "head")
    eng = create_engine(PG_URL, pool_size=15, max_overflow=10)
    yield sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    eng.dispose()


def test_alembic_0013_roundtrip_and_same_wh_check(pg_sf):
    command.downgrade(_cfg(PG_URL), "0012_create_sales_orders")
    command.upgrade(_cfg(PG_URL), "head")
    ids = _seed_pg(pg_sf)
    with pg_sf() as db:
        db.add(StockTransfer(company_id=ids["c"], source_warehouse_id=ids["wh1"], destination_warehouse_id=ids["wh1"], transfer_number="TR-BAD", transfer_date=date.today(), status="DRAFT", created_by_id=ids["u"]))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_concurrent_transfer_numbering_dispatch_and_receipt(pg_sf):
    ids = _seed_pg(pg_sf)

    def create_w(_i: int) -> str:
        with pg_sf() as db:
            u = db.get(User, ids["u"])
            t = create_transfer(db, company_id=ids["c"], actor=u, allowed_warehouse_ids=None, payload=StockTransferCreateIn(source_warehouse_id=ids["wh1"], destination_warehouse_id=ids["wh2"], transfer_date=date.today(), lines=[StockTransferLineIn(product_id=ids["p"], requested_qty="1")]))
            return t.transfer_number

    with ThreadPoolExecutor(max_workers=8) as pool:
        nums = list(pool.map(create_w, range(10)))
    assert sorted(nums) == [f"TR-{i:06d}" for i in range(1, 11)]

    # Main transfer for 10 pcs -> concurrent dispatches of 4 (exactly 2 succeed, 3 rejected with 409/422)
    with pg_sf() as db:
        u = db.get(User, ids["u"])
        t = create_transfer(db, company_id=ids["c"], actor=u, allowed_warehouse_ids=None, payload=StockTransferCreateIn(source_warehouse_id=ids["wh1"], destination_warehouse_id=ids["wh2"], transfer_date=date.today(), lines=[StockTransferLineIn(product_id=ids["p"], requested_qty="10")]))
        submit_transfer(db, transfer_id=t.id, actor=u, company_id=ids["c"], allowed_warehouse_ids=None)
        approve_transfer(db, transfer_id=t.id, payload=TransferApproveIn(), actor=u, company_id=ids["c"])
        tid, lid = t.id, t.lines[0].id

    def disp_w(_i: int) -> str:
        with pg_sf() as db:
            u = db.get(User, ids["u"])
            try:
                dispatch_transfer(db, transfer_id=tid, actor=u, company_id=ids["c"], allowed_warehouse_ids=None, payload=TransferDispatchIn(lines=[TransferDispatchLineIn(transfer_line_id=lid, dispatched_qty="4")]))
                return "OK"
            except TransferError as e:
                return f"ERR:{e.status_code}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        dres = list(pool.map(disp_w, range(5)))
    assert dres.count("OK") == 2
    assert dres.count("ERR:422") + dres.count("ERR:409") == 3

    # Concurrent receipts of 4 each from 8 in-transit -> exactly 2 succeed!
    def rec_w(_i: int) -> str:
        with pg_sf() as db:
            u = db.get(User, ids["u"])
            try:
                receive_transfer(db, transfer_id=tid, actor=u, company_id=ids["c"], allowed_warehouse_ids=None, payload=TransferReceiptIn(lines=[TransferReceiptLineIn(transfer_line_id=lid, accepted_qty="4", rejected_qty="0")]))
                return "OK"
            except TransferError as e:
                return f"ERR:{e.status_code}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        rres = list(pool.map(rec_w, range(4)))
    assert rres.count("OK") == 2

    with pg_sf() as db:
        src = db.scalar(select(InventoryBalance).where(InventoryBalance.company_id == ids["c"], InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p"]))
        dst = db.scalar(select(InventoryBalance).where(InventoryBalance.company_id == ids["c"], InventoryBalance.warehouse_id == ids["wh2"], InventoryBalance.product_id == ids["p"]))
        assert Decimal(src.on_hand_qty) == Decimal("2.0000")
        assert Decimal(dst.on_hand_qty) == Decimal("8.0000")
        led_sum = sum(Decimal(e.quantity_delta) for e in db.scalars(select(StockLedgerEntry).where(StockLedgerEntry.company_id == ids["c"], StockLedgerEntry.product_id == ids["p"])).all())
        assert led_sum == Decimal("0.0000")  # conservation of stock across warehouses!
