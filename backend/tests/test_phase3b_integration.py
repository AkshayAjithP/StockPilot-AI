import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Product,
    User,
    UserRole,
    Warehouse,
    WarehouseBin,
    WarehouseZone,
)
from app.services.tracking_integration_service import (
    TrackingIntegrationError,
    allocate_to_bin,
    deduct_batches_fefo,
    deduct_from_bin,
    issue_serials,
    receive_into_batch,
    receive_serials,
    restore_serial_on_return,
    transfer_batch_identity,
)


def _seed(db: Session):
    c = Company(id=uuid.uuid4(), code="P3BI-C", name="P3B Int", slug="p3bi-c", is_active=True)
    db.add(c)
    db.flush()
    w1 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="IWH1", name="WH1", is_active=True)
    w2 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="IWH2", name="WH2", is_active=True)
    cat = Category(id=uuid.uuid4(), company_id=c.id, code="ICAT", name="Cat", is_active=True)
    user = User(id=uuid.uuid4(), email="p3bi@example.com", full_name="Admin", password_hash=hash_password("Pass123!@#"), role=UserRole.COMPANY_ADMIN.value, company_id=c.id, is_active=True)
    db.add_all([w1, w2, cat, user])
    db.flush()
    prod = Product(id=uuid.uuid4(), company_id=c.id, category_id=cat.id, sku="P3BI-SKU", name="Tracked Item", unit_of_measure="pcs", track_batches=True, track_serials=True, track_expiry=True, is_active=True)
    z1 = WarehouseZone(id=uuid.uuid4(), company_id=c.id, warehouse_id=w1.id, code="Z1", name="Zone 1", is_active=True)
    db.add_all([prod, z1])
    db.flush()
    b1 = WarehouseBin(id=uuid.uuid4(), company_id=c.id, warehouse_id=w1.id, zone_id=z1.id, code="B1", name="Bin 1", is_active=True)
    b2 = WarehouseBin(id=uuid.uuid4(), company_id=c.id, warehouse_id=w2.id, code="B2", name="Bin 2", is_active=True)
    db.add_all([b1, b2])
    db.commit()
    return c, w1, w2, prod, b1, b2


def test_g20_batch_fefo_serial_transfer_and_return_lifecycle(test_db_session: Session):
    db = test_db_session
    c, w1, w2, prod, _, _ = _seed(db)
    today = date.today()

    # Invalid mfg/expiry rejected
    with pytest.raises(TrackingIntegrationError):
        receive_into_batch(
            db,
            company_id=c.id,
            warehouse_id=w1.id,
            product_id=prod.id,
            qty=Decimal("5"),
            batch_number="BAD",
            manufacturing_date=today,
            expiry_date=today - timedelta(days=1),
        )

    # Receive expired, early, and late batches
    receive_into_batch(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, qty=Decimal("10"), batch_number="EXP", expiry_date=today - timedelta(days=2))
    early = receive_into_batch(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, qty=Decimal("5"), batch_number="EARLY", expiry_date=today + timedelta(days=10))
    receive_into_batch(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, qty=Decimal("10"), batch_number="LATE", expiry_date=today + timedelta(days=60))

    # FEFO skips expired, takes EARLY (5) then LATE (2)
    taken = deduct_batches_fefo(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, qty=Decimal("7"))
    assert [(b.batch_number, q) for b, q in taken] == [("EARLY", Decimal("5.0000")), ("LATE", Decimal("2.0000"))]
    assert early.status == "DEPLETED"

    # Explicit expired batch blocked
    with pytest.raises(TrackingIntegrationError):
        deduct_batches_fefo(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, qty=Decimal("1"), explicit_batch_number="EXP")

    # Transfer preserves batch identity & expiry into WH2
    src, dst = transfer_batch_identity(
        db,
        company_id=c.id,
        source_warehouse_id=w1.id,
        destination_warehouse_id=w2.id,
        product_id=prod.id,
        batch_number="LATE",
        qty=Decimal("3"),
    )
    assert src.quantity_on_hand == Decimal("5.0000")
    assert dst.quantity_on_hand == Decimal("3.0000")
    assert dst.expiry_date == src.expiry_date

    # Serial uniqueness, issue, duplicate-issue block, and return restoration
    receive_serials(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_numbers=["SN-A", "SN-B"], batch_id=src.id)
    with pytest.raises(TrackingIntegrationError):
        receive_serials(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_numbers=["SN-A"])

    issued = issue_serials(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_numbers=["SN-A"])
    assert issued[0].status == "ISSUED"
    with pytest.raises(TrackingIntegrationError):
        issue_serials(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_numbers=["SN-A"])

    restored = restore_serial_on_return(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_number="SN-A", damaged=False)
    assert restored.status == "AVAILABLE"
    damaged = restore_serial_on_return(db, company_id=c.id, warehouse_id=w1.id, product_id=prod.id, serial_number="SN-B", damaged=True)
    assert damaged.status == "DAMAGED"


def test_g21_bin_allocate_deduct_overdraw_and_cross_warehouse_block(test_db_session: Session):
    db = test_db_session
    c, w1, w2, prod, b1, b2 = _seed(db)

    # Cross-warehouse allocation blocked
    with pytest.raises(TrackingIntegrationError):
        allocate_to_bin(db, company_id=c.id, warehouse_id=w1.id, bin_id=b2.id, product_id=prod.id, qty=Decimal("5"))

    # Allocate & deduct
    a = allocate_to_bin(db, company_id=c.id, warehouse_id=w1.id, bin_id=b1.id, product_id=prod.id, qty=Decimal("10"))
    assert a.quantity == Decimal("10.0000")

    d = deduct_from_bin(db, company_id=c.id, warehouse_id=w1.id, bin_id=b1.id, product_id=prod.id, qty=Decimal("4"))
    assert d.quantity == Decimal("6.0000")

    # Over-deduction blocked
    with pytest.raises(TrackingIntegrationError):
        deduct_from_bin(db, company_id=c.id, warehouse_id=w1.id, bin_id=b1.id, product_id=prod.id, qty=Decimal("99"))
