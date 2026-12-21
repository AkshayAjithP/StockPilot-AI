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
    Customer,
    InventoryBalance,
    Product,
    SalesOrder,
    StockLedgerEntry,
    User,
    UserRole,
    Warehouse,
)
from app.schemas.sales_orders import (
    GoodsIssueCreateIn,
    GoodsIssueLineIn,
    SOApproveIn,
    SalesOrderCreateIn,
    SalesOrderLineIn,
)
from app.services.sales_order_service import (
    SOError,
    approve_sales_order,
    create_sales_order,
    get_reservation_reconciliation,
    post_goods_issue,
    submit_sales_order,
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


def _seed_pg_so_world(SessionLocal, *, on_hand: Decimal = Decimal("10.0000")):
    with SessionLocal() as db:
        c1 = Company(code=f"S1-{uuid.uuid4().hex[:6]}", name="SO PG 1", slug=f"s1-{uuid.uuid4().hex[:6]}", is_active=True)
        c2 = Company(code=f"S2-{uuid.uuid4().hex[:6]}", name="SO PG 2", slug=f"s2-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([c1, c2])
        db.flush()
        wh1 = Warehouse(company_id=c1.id, code="WH1", name="WH1", is_active=True)
        cat1 = Category(company_id=c1.id, code="CAT1", name="Cat1", is_active=True)
        db.add_all([wh1, cat1])
        db.flush()
        p1 = Product(company_id=c1.id, category_id=cat1.id, sku="SO-PG-1", name="Item", unit_of_measure="Piece (pcs)", is_active=True)
        cust1 = Customer(company_id=c1.id, code="CU1", name="Cust1", is_active=True)
        cust2 = Customer(company_id=c2.id, code="CU2", name="ForeignCust", is_active=True)
        ca = User(company_id=c1.id, full_name="SO CA", email=f"soca-{uuid.uuid4().hex[:6]}@test.com", password_hash=hash_password("Pass#1234!"), role=UserRole.COMPANY_ADMIN.value, is_active=True)
        db.add_all([p1, cust1, cust2, ca])
        db.flush()
        db.add(InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=on_hand, reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")))
        db.commit()
        return {"c1": c1.id, "c2": c2.id, "wh1": wh1.id, "p1": p1.id, "cust1": cust1.id, "cust2": cust2.id, "ca": ca.id}


@pytest.fixture(scope="module")
def pg_session_factory():
    _assert_local_pg(PG_URL)
    cfg = _make_alembic_cfg(PG_URL)
    command.upgrade(cfg, "head")
    engine = create_engine(PG_URL, pool_size=15, max_overflow=10)
    yield sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    engine.dispose()


def test_alembic_0012_roundtrip_and_composite_fk(pg_session_factory):
    cfg = _make_alembic_cfg(PG_URL)
    command.downgrade(cfg, "0011_create_purchase_orders")
    command.upgrade(cfg, "head")

    ids = _seed_pg_so_world(pg_session_factory)
    with pg_session_factory() as db:
        db.add(
            SalesOrder(
                company_id=ids["c1"],
                customer_id=ids["cust2"],  # foreign company customer!
                warehouse_id=ids["wh1"],
                so_number="SO-BAD-FK",
                order_date=date.today(),
                currency_code="INR",
                status="DRAFT",
                created_by_id=ids["ca"],
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_concurrent_so_numbering_and_approval_reservation(pg_session_factory):
    ids = _seed_pg_so_world(pg_session_factory, on_hand=Decimal("10.0000"))

    # 10 concurrent SO creations -> unique SO-000001..SO-000010
    def create_worker(_i: int) -> tuple[uuid.UUID, str]:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            so = create_sales_order(
                db,
                company_id=ids["c1"],
                actor=actor,
                allowed_warehouse_ids=None,
                payload=SalesOrderCreateIn(
                    customer_id=ids["cust1"],
                    warehouse_id=ids["wh1"],
                    order_date=date.today(),
                    lines=[SalesOrderLineIn(product_id=ids["p1"], ordered_qty="4", unit_price="100")],
                ),
            )
            submit_sales_order(db, so_id=so.id, actor=actor, company_id=ids["c1"], allowed_warehouse_ids=None)
            return so.id, so.so_number

    with ThreadPoolExecutor(max_workers=8) as pool:
        created = list(pool.map(create_worker, range(10)))

    nums = [c[1] for c in created]
    assert sorted(nums) == [f"SO-{i:06d}" for i in range(1, 11)]

    # Race approving 5 SOs (each needs 4, only 10 available): exactly 2 succeed, 3 get 409!
    def approve_worker(so_id: uuid.UUID) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            try:
                approve_sales_order(db, so_id=so_id, payload=SOApproveIn(), actor=actor, company_id=ids["c1"])
                return "OK"
            except SOError as exc:
                return f"ERR:{exc.status_code}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(approve_worker, [c[0] for c in created[:5]]))

    assert results.count("OK") == 2
    assert results.count("ERR:409") == 3

    with pg_session_factory() as db:
        bal = db.scalar(select(InventoryBalance).where(InventoryBalance.company_id == ids["c1"], InventoryBalance.product_id == ids["p1"]))
        assert Decimal(bal.on_hand_qty) == Decimal("10.0000")
        assert Decimal(bal.reserved_qty) == Decimal("8.0000")
        assert get_reservation_reconciliation(db, company_id=ids["c1"]).mismatched_count == 0


def test_concurrent_goods_issues_and_idempotency(pg_session_factory):
    ids = _seed_pg_so_world(pg_session_factory, on_hand=Decimal("10.0000"))

    with pg_session_factory() as db:
        actor = db.get(User, ids["ca"])
        so = create_sales_order(
            db,
            company_id=ids["c1"],
            actor=actor,
            allowed_warehouse_ids=None,
            payload=SalesOrderCreateIn(
                customer_id=ids["cust1"],
                warehouse_id=ids["wh1"],
                order_date=date.today(),
                lines=[SalesOrderLineIn(product_id=ids["p1"], ordered_qty="10", unit_price="100")],
            ),
        )
        submit_sales_order(db, so_id=so.id, actor=actor, company_id=ids["c1"], allowed_warehouse_ids=None)
        approve_sales_order(db, so_id=so.id, payload=SOApproveIn(), actor=actor, company_id=ids["c1"])
        so_id = so.id
        line_id = so.lines[0].id

    # 5 threads racing to issue 4 each: exactly 2 succeed, 3 fail with 409
    def issue_worker(_i: int) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            try:
                gi = post_goods_issue(
                    db,
                    so_id=so_id,
                    actor=actor,
                    company_id=ids["c1"],
                    allowed_warehouse_ids=None,
                    payload=GoodsIssueCreateIn(lines=[GoodsIssueLineIn(sales_order_line_id=line_id, issued_qty="4")]),
                )
                return f"OK:{gi.issue_number}"
            except SOError as exc:
                return f"ERR:{exc.status_code}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(issue_worker, range(5)))

    assert sum(1 for r in results if r.startswith("OK:")) == 2
    assert sum(1 for r in results if r == "ERR:409") == 3

    # 4 threads with same Idempotency-Key for remaining 2 -> applied once
    idem = f"gi-idem-{uuid.uuid4().hex}"

    def idem_worker(_i: int) -> str:
        with pg_session_factory() as db:
            actor = db.get(User, ids["ca"])
            gi = post_goods_issue(
                db,
                so_id=so_id,
                actor=actor,
                company_id=ids["c1"],
                allowed_warehouse_ids=None,
                header_idempotency_key=idem,
                payload=GoodsIssueCreateIn(lines=[GoodsIssueLineIn(sales_order_line_id=line_id, issued_qty="2")]),
            )
            return gi.issue_number

    with ThreadPoolExecutor(max_workers=4) as pool:
        idem_res = list(pool.map(idem_worker, range(4)))
    assert len(set(idem_res)) == 1

    with pg_session_factory() as db:
        bal = db.scalar(select(InventoryBalance).where(InventoryBalance.company_id == ids["c1"], InventoryBalance.product_id == ids["p1"]))
        assert Decimal(bal.on_hand_qty) == Decimal("0.0000")
        assert Decimal(bal.reserved_qty) == Decimal("0.0000")
        ledger_sum = sum(
            Decimal(e.quantity_delta)
            for e in db.scalars(select(StockLedgerEntry).where(StockLedgerEntry.company_id == ids["c1"], StockLedgerEntry.product_id == ids["p1"])).all()
        )
        assert ledger_sum == Decimal("-10.0000")
        assert get_reservation_reconciliation(db, company_id=ids["c1"]).mismatched_count == 0
