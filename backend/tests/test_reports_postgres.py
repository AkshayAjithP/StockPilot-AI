import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    User,
    UserRole,
    Warehouse,
)

PG_URL = os.environ.get("STOCKPILOT_TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="STOCKPILOT_TEST_POSTGRES_URL is not set; skipping PostgreSQL reports integration test.",
)


def _alembic_cfg(url: str) -> Config:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cfg = Config(os.path.join(base, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(base, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_reports_postgres_aggregations():
    assert PG_URL is not None
    prev_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = PG_URL
    get_settings.cache_clear()
    cfg = _alembic_cfg(PG_URL)
    command.upgrade(cfg, "head")

    engine = create_engine(PG_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        db = SessionLocal()
        try:
            c = Company(code="PGRP-1", name="PG Reports Co", slug="pgrp-1", is_active=True)
            db.add(c)
            db.flush()
            wh = Warehouse(company_id=c.id, code="PW1", name="PG WH1", is_active=True)
            cat = Category(company_id=c.id, code="PGC", name="PG Cat", is_active=True)
            db.add_all([wh, cat])
            db.flush()
            p = Product(company_id=c.id, category_id=cat.id, sku="PG-SKU-1", name="PG Bolt", unit_of_measure="Piece (pcs)", is_active=True)
            ca = User(company_id=c.id, full_name="PG Admin", email="pgrp.ca@test.com", password_hash=hash_password("StrongPass#123!"), role=UserRole.COMPANY_ADMIN.value, is_active=True)
            db.add_all([p, ca])
            db.flush()
            prev_dt = datetime.now(timezone.utc) - timedelta(days=35)
            now_dt = datetime.now(timezone.utc)
            db.add_all([
                InventoryBalance(company_id=c.id, warehouse_id=wh.id, product_id=p.id, on_hand_qty=Decimal("25.0000"), reserved_qty=Decimal("5.0000"), incoming_qty=Decimal("0.0000"), low_stock_threshold=Decimal("30.0000")),
                StockLedgerEntry(company_id=c.id, warehouse_id=wh.id, product_id=p.id, movement_type="OPENING_STOCK", quantity_delta=Decimal("10.0000"), previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("10.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="opening_stock", transaction_date=prev_dt, created_by_id=ca.id, created_at=prev_dt),
                StockLedgerEntry(company_id=c.id, warehouse_id=wh.id, product_id=p.id, movement_type="ADJUSTMENT_IN", quantity_delta=Decimal("15.0000"), previous_on_hand=Decimal("10.0000"), new_on_hand=Decimal("25.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="stock_adjustment", transaction_date=now_dt, created_by_id=ca.id, created_at=now_dt),
            ])
            db.commit()
        finally:
            db.close()

        app = create_app()
        get_settings.cache_clear()

        def _override_db():
            s = SessionLocal()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        client = TestClient(app)
        login_r = client.post("/api/v1/auth/login", json={"email": "pgrp.ca@test.com", "password": "StrongPass#123!"})
        assert login_r.status_code == 200, login_r.text

        inv = client.get("/api/v1/reports/inventory/summary")
        assert inv.status_code == 200, inv.text
        assert inv.json()["total_on_hand_qty"] == "25.0000"
        assert inv.json()["total_available_qty"] == "20.0000"
        assert inv.json()["low_stock_count"] == 1

        today = datetime.now(timezone.utc).date()
        mov = client.get(
            "/api/v1/reports/inventory/movements",
            params={"date_from": (today - timedelta(days=2)).isoformat(), "date_to": today.isoformat()},
        )
        assert mov.status_code == 200, mov.text
        assert mov.json()["opening_balance"] == "10.0000"
        assert mov.json()["total_incoming_qty"] == "15.0000"
        assert mov.json()["closing_balance"] == "25.0000"

        for path in [
            "/api/v1/reports/overview",
            "/api/v1/reports/purchases/summary",
            "/api/v1/reports/sales/summary",
            "/api/v1/reports/transfers/summary",
            "/api/v1/reports/valuation",
        ]:
            resp = client.get(path)
            assert resp.status_code == 200, f"{path}: {resp.text}"
    finally:
        engine.dispose()
        if prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db_url
        get_settings.cache_clear()
