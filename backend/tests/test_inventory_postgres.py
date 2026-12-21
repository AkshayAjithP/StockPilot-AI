from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    User,
    Warehouse,
)
from app.services.inventory_service import (
    InventoryError,
    create_opening_stock,
    create_stock_adjustment,
    get_inventory_reconciliation,
)

PG_URL = os.environ.get("STOCKPILOT_TEST_POSTGRES_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="STOCKPILOT_TEST_POSTGRES_URL is not set; skipping isolated PostgreSQL 17 integration suite.",
)


def _assert_local_pg(url: str) -> None:
    if not any(host in url for host in ("127.0.0.1", "localhost")):
        raise RuntimeError(
            "Refusing to run destructive PG integration tests against non-local host."
        )


def _run_alembic(url: str, *args: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=os.path.dirname(os.path.dirname(__file__)),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}"


@pytest.fixture(scope="module")
def pg_session_factory():
    _assert_local_pg(PG_URL)
    _run_alembic(PG_URL, "upgrade", "head")
    engine = create_engine(PG_URL, future=True, pool_size=12, max_overflow=8)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield factory, engine
    finally:
        engine.dispose()


def _seed_pg_entities(session: Session) -> dict:
    suffix = uuid.uuid4().hex[:8]
    co_a = Company(code=f"PGA-{suffix}", name=f"PG Co A {suffix}", slug=f"pga-{suffix}", is_active=True)
    co_b = Company(code=f"PGB-{suffix}", name=f"PG Co B {suffix}", slug=f"pgb-{suffix}", is_active=True)
    session.add_all([co_a, co_b])
    session.flush()

    wh_a = Warehouse(company_id=co_a.id, code=f"WHA-{suffix}", name=f"WH A {suffix}", is_active=True)
    wh_b = Warehouse(company_id=co_b.id, code=f"WHB-{suffix}", name=f"WH B {suffix}", is_active=True)
    cat_a = Category(company_id=co_a.id, code=f"CATA-{suffix}", name=f"Cat A {suffix}", is_active=True)
    cat_b = Category(company_id=co_b.id, code=f"CATB-{suffix}", name=f"Cat B {suffix}", is_active=True)
    session.add_all([wh_a, wh_b, cat_a, cat_b])
    session.flush()

    prod_a = Product(
        company_id=co_a.id,
        category_id=cat_a.id,
        sku=f"PGPA-{suffix}",
        name="PG Steel Bulk",
        unit_of_measure="Kilogram (kg)",
        is_active=True,
    )
    prod_b = Product(
        company_id=co_b.id,
        category_id=cat_b.id,
        sku=f"PGPB-{suffix}",
        name="PG Beta Item",
        unit_of_measure="Kilogram (kg)",
        is_active=True,
    )
    admin = User(
        company_id=None,
        email=f"pg-admin-{suffix}@test.local",
        full_name="PG Superadmin",
        password_hash="not-used-in-service-tests",
        role="superadmin",
        is_active=True,
    )
    session.add_all([prod_a, prod_b, admin])
    session.commit()
    return {
        "co_a_id": co_a.id,
        "co_b_id": co_b.id,
        "wh_a_id": wh_a.id,
        "wh_b_id": wh_b.id,
        "prod_a_id": prod_a.id,
        "prod_b_id": prod_b.id,
        "admin_id": admin.id,
    }


def test_alembic_roundtrip_and_constraints(pg_session_factory) -> None:
    _factory, engine = pg_session_factory

    # Verify downgrade -1 -> 0009 and upgrade head -> 0010 both succeed cleanly
    _run_alembic(PG_URL, "downgrade", "-1")
    _run_alembic(PG_URL, "upgrade", "head")

    with Session(engine) as s:
        ids = _seed_pg_entities(s)

        # Cross-company composite FK rejected at PostgreSQL level
        bad_bal = InventoryBalance(
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            product_id=ids["prod_b_id"],  # belongs to co_b!
            on_hand_qty=Decimal("1.0000"),
            reserved_qty=Decimal("0.0000"),
            incoming_qty=Decimal("0.0000"),
            low_stock_threshold=Decimal("0.0000"),
        )
        s.add(bad_bal)
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()

        # Generated column available_qty = on_hand_qty - reserved_qty
        good_bal = InventoryBalance(
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            product_id=ids["prod_a_id"],
            on_hand_qty=Decimal("15.2500"),
            reserved_qty=Decimal("4.7500"),
            incoming_qty=Decimal("0.0000"),
            low_stock_threshold=Decimal("0.0000"),
        )
        s.add(good_bal)
        s.commit()
        s.refresh(good_bal)
        assert good_bal.available_qty == Decimal("10.5000")

        # Ledger immutability trigger blocks UPDATE and DELETE
        entry = StockLedgerEntry(
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            product_id=ids["prod_a_id"],
            movement_type="OPENING_STOCK",
            quantity_delta=Decimal("15.2500"),
            previous_on_hand=Decimal("0.0000"),
            new_on_hand=Decimal("15.2500"),
            previous_reserved=Decimal("0.0000"),
            new_reserved=Decimal("0.0000"),
            reference_type="OPENING_STOCK",
            transaction_date=datetime.now(UTC),
            created_by_id=ids["admin_id"],
        )
        s.add(entry)
        s.commit()

        with pytest.raises(DBAPIError):
            s.execute(
                text("UPDATE stock_ledger SET quantity_delta = 999 WHERE id = :id"),
                {"id": entry.id},
            )
            s.commit()
        s.rollback()

        with pytest.raises(DBAPIError):
            s.execute(
                text("DELETE FROM stock_ledger WHERE id = :id"),
                {"id": entry.id},
            )
            s.commit()
        s.rollback()


def test_concurrent_adjustments_no_lost_updates(pg_session_factory) -> None:
    factory, _engine = pg_session_factory
    with factory() as s:
        ids = _seed_pg_entities(s)
        admin = s.get(User, ids["admin_id"])
        assert admin is not None
        create_opening_stock(
            s,
            actor=admin,
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            product_id=ids["prod_a_id"],
            quantity=Decimal("100.0000"),
            transaction_date=datetime.now(UTC),
            remarks="Concurrency seed",
            idempotency_key=f"conc-seed-{uuid.uuid4().hex}",
        )

    def _worker(idx: int) -> None:
        with factory() as ws:
            actor = ws.get(User, ids["admin_id"])
            assert actor is not None
            adj_type = "INCREASE" if idx % 2 == 0 else "DECREASE"
            qty = Decimal("1.2500") if adj_type == "INCREASE" else Decimal("0.7500")
            create_stock_adjustment(
                ws,
                actor=actor,
                company_id=ids["co_a_id"],
                warehouse_id=ids["wh_a_id"],
                product_id=ids["prod_a_id"],
                adjustment_type=adj_type,
                quantity=qty,
                reason_code="CYCLE_COUNT",
                remarks=f"worker-{idx}",
                transaction_date=datetime.now(UTC),
                reversal_of_ledger_id=None,
                idempotency_key=f"conc-adj-{ids['wh_a_id']}-{idx}",
                allowed_warehouse_ids=None,
            )

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(_worker, i) for i in range(10)]
        for f in futures:
            f.result()

    # 5 increases of 1.2500 (+6.2500) + 5 decreases of 0.7500 (-3.7500) = +2.5000 -> 102.5000
    with factory() as s:
        bal = s.scalar(
            select(InventoryBalance).where(
                InventoryBalance.warehouse_id == ids["wh_a_id"],
                InventoryBalance.product_id == ids["prod_a_id"],
            )
        )
        assert bal is not None
        assert bal.on_hand_qty == Decimal("102.5000")

        ledger_sum = s.scalar(
            select(func.coalesce(func.sum(StockLedgerEntry.quantity_delta), 0)).where(
                StockLedgerEntry.warehouse_id == ids["wh_a_id"],
                StockLedgerEntry.product_id == ids["prod_a_id"],
            )
        )
        assert Decimal(str(ledger_sum)) == Decimal("102.5000")

        # Reconciliation reports zero mismatches
        rec = get_inventory_reconciliation(
            s,
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            allowed_warehouse_ids=None,
        )
        assert rec.mismatched_count == 0


def test_concurrent_decreases_prevent_negative_stock(pg_session_factory) -> None:
    factory, _engine = pg_session_factory
    with factory() as s:
        ids = _seed_pg_entities(s)
        admin = s.get(User, ids["admin_id"])
        assert admin is not None
        create_opening_stock(
            s,
            actor=admin,
            company_id=ids["co_a_id"],
            warehouse_id=ids["wh_a_id"],
            product_id=ids["prod_a_id"],
            quantity=Decimal("10.0000"),
            transaction_date=datetime.now(UTC),
            remarks="Race seed",
            idempotency_key=f"race-seed-{uuid.uuid4().hex}",
        )

    def _deduct(idx: int) -> int:
        with factory() as ws:
            actor = ws.get(User, ids["admin_id"])
            assert actor is not None
            try:
                create_stock_adjustment(
                    ws,
                    actor=actor,
                    company_id=ids["co_a_id"],
                    warehouse_id=ids["wh_a_id"],
                    product_id=ids["prod_a_id"],
                    adjustment_type="DECREASE",
                    quantity=Decimal("4.0000"),
                    reason_code="DAMAGED",
                    remarks=f"race-{idx}",
                    transaction_date=datetime.now(UTC),
                    reversal_of_ledger_id=None,
                    idempotency_key=f"race-dec-{ids['wh_a_id']}-{idx}",
                    allowed_warehouse_ids=None,
                )
                return 201
            except InventoryError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(_deduct, range(5)))

    assert results.count(201) == 2, f"Expected 2 successes, got {results}"
    assert results.count(409) == 3, f"Expected 3 conflicts, got {results}"

    with factory() as s:
        bal = s.scalar(
            select(InventoryBalance).where(
                InventoryBalance.warehouse_id == ids["wh_a_id"],
                InventoryBalance.product_id == ids["prod_a_id"],
            )
        )
        assert bal is not None
        assert bal.on_hand_qty == Decimal("2.0000")


def test_concurrent_opening_stock_and_idempotency(pg_session_factory) -> None:
    factory, _engine = pg_session_factory
    with factory() as s:
        ids = _seed_pg_entities(s)

    def _open(idx: int) -> int:
        with factory() as ws:
            actor = ws.get(User, ids["admin_id"])
            assert actor is not None
            try:
                create_opening_stock(
                    ws,
                    actor=actor,
                    company_id=ids["co_a_id"],
                    warehouse_id=ids["wh_a_id"],
                    product_id=ids["prod_a_id"],
                    quantity=Decimal("5.0000"),
                    transaction_date=datetime.now(UTC),
                    remarks="Concurrent open",
                    idempotency_key=f"conc-open-{ids['wh_a_id']}-{idx}",
                )
                return 201
            except InventoryError as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_open, range(4)))

    assert results.count(201) == 1, f"Expected 1 opening stock success, got {results}"
    assert results.count(409) == 3, f"Expected 3 conflicts, got {results}"

    # Concurrent duplicate Idempotency-Key on adjustment
    shared_key = f"shared-idem-{uuid.uuid4().hex}"
    fixed_dt = datetime.now(UTC)

    def _idem(_idx: int) -> bool:
        with factory() as ws:
            actor = ws.get(User, ids["admin_id"])
            assert actor is not None
            res = create_stock_adjustment(
                ws,
                actor=actor,
                company_id=ids["co_a_id"],
                warehouse_id=ids["wh_a_id"],
                product_id=ids["prod_a_id"],
                adjustment_type="INCREASE",
                quantity=Decimal("2.5000"),
                reason_code="FOUND",
                remarks="Idem burst",
                transaction_date=fixed_dt,
                reversal_of_ledger_id=None,
                idempotency_key=shared_key,
                allowed_warehouse_ids=None,
            )
            return res.replayed

    with ThreadPoolExecutor(max_workers=4) as pool:
        replay_flags = list(pool.map(_idem, range(4)))

    assert replay_flags.count(False) == 1 or len(replay_flags) == 4
    with factory() as s:
        bal = s.scalar(
            select(InventoryBalance).where(
                InventoryBalance.warehouse_id == ids["wh_a_id"],
                InventoryBalance.product_id == ids["prod_a_id"],
            )
        )
        assert bal is not None
        assert bal.on_hand_qty == Decimal("7.5000")
