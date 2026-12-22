import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    InventoryBalance,
    InventoryCostBalance,
    InventoryValuationMovement,
    Product,
    StockLedgerEntry,
    User,
    UserRole,
    Warehouse,
)
from app.services.valuation_service import (
    apply_incoming_cost,
    apply_outgoing_cost,
    apply_reversal_cost,
    get_transfer_dispatch_unit_cost,
    get_valuation_unit_cost_for_ledger_entry,
)


def _seed(db: Session):
    c = Company(id=uuid.uuid4(), code="VINT-C", name="ValInt Corp", slug="vint-c", is_active=True)
    db.add(c)
    db.flush()
    wh1 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="VWH1", name="Source WH", is_active=True)
    wh2 = Warehouse(id=uuid.uuid4(), company_id=c.id, code="VWH2", name="Dest WH", is_active=True)
    cat = Category(id=uuid.uuid4(), company_id=c.id, code="VCAT", name="Val Cat", is_active=True)
    user = User(
        id=uuid.uuid4(),
        email="vint.ca@example.com",
        full_name="ValInt Admin",
        password_hash=hash_password("Pass123!@#"),
        role=UserRole.COMPANY_ADMIN.value,
        company_id=c.id,
        is_active=True,
    )
    db.add_all([wh1, wh2, cat, user])
    db.flush()
    prod = Product(
        id=uuid.uuid4(),
        company_id=c.id,
        category_id=cat.id,
        sku="VINT-SKU1",
        name="Val Widget",
        unit_of_measure="pcs",
        is_active=True,
    )
    db.add(prod)
    db.commit()
    return c, wh1, wh2, prod, user


def _make_ledger(db: Session, c_id, w_id, p_id, mtype, delta, prev_oh, new_oh, u_id):
    entry = StockLedgerEntry(
        id=uuid.uuid4(),
        company_id=c_id,
        warehouse_id=w_id,
        product_id=p_id,
        movement_type=mtype,
        quantity_delta=Decimal(str(delta)),
        previous_on_hand=Decimal(str(prev_oh)),
        new_on_hand=Decimal(str(new_oh)),
        previous_reserved=Decimal("0"),
        new_reserved=Decimal("0"),
        reference_type="TEST",
        reference_id=uuid.uuid4(),
        idempotency_key=f"test:{uuid.uuid4()}",
        created_by_id=u_id,
    )
    db.add(entry)
    db.flush()
    return entry


def test_g06_all_five_integrations_idempotency_and_reconciliation(test_db_session: Session):
    db = test_db_session
    c, wh1, wh2, prod, user = _seed(db)

    # 1. Receipt 10 units @ 100.00 into WH1 -> total = 1000.00
    l_grn = _make_ledger(db, c.id, wh1.id, prod.id, "PURCHASE_RECEIPT", 10, 0, 10, user.id)
    m_grn = apply_incoming_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        existing_qty=Decimal("0"),
        received_qty=Decimal("10"),
        unit_cost=Decimal("100.00"),
        movement_type="PURCHASE_RECEIPT",
        stock_ledger_entry_id=l_grn.id,
        source_reference="GRN-1",
        idempotency_key="val:test:grn1",
        actor=user,
    )
    # Idempotency retry returns exact same row
    m_grn_retry = apply_incoming_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        existing_qty=Decimal("0"),
        received_qty=Decimal("10"),
        unit_cost=Decimal("100.00"),
        movement_type="PURCHASE_RECEIPT",
        stock_ledger_entry_id=l_grn.id,
        source_reference="GRN-1",
        idempotency_key="val:test:grn1",
        actor=user,
    )
    assert m_grn_retry.id == m_grn.id

    # 2. Stock Transfer 4 units WH1 -> WH2 (must preserve company-wide value = 1000.00)
    l_tout = _make_ledger(db, c.id, wh1.id, prod.id, "TRANSFER_OUT", -4, 10, 6, user.id)
    apply_outgoing_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        new_qty=Decimal("6"),
        issued_qty=Decimal("4"),
        movement_type="TRANSFER_OUT",
        stock_ledger_entry_id=l_tout.id,
        source_reference="TR-001 (D1)",
        idempotency_key="val:test:tout1",
        actor=user,
    )
    tr_cost = get_transfer_dispatch_unit_cost(
        db, company_id=c.id, source_warehouse_id=wh1.id, product_id=prod.id, transfer_number="TR-001"
    )
    assert tr_cost == Decimal("100.000000")

    l_tin = _make_ledger(db, c.id, wh2.id, prod.id, "TRANSFER_IN", 4, 0, 4, user.id)
    apply_incoming_cost(
        db,
        company_id=c.id,
        warehouse_id=wh2.id,
        product_id=prod.id,
        existing_qty=Decimal("0"),
        received_qty=Decimal("4"),
        unit_cost=tr_cost,
        movement_type="TRANSFER_IN",
        stock_ledger_entry_id=l_tin.id,
        source_reference="TR-001 (R1)",
        idempotency_key="val:test:tin1",
        actor=user,
    )
    cb1 = db.execute(select(InventoryCostBalance).where(InventoryCostBalance.warehouse_id == wh1.id, InventoryCostBalance.product_id == prod.id)).scalar_one()
    cb2 = db.execute(select(InventoryCostBalance).where(InventoryCostBalance.warehouse_id == wh2.id, InventoryCostBalance.product_id == prod.id)).scalar_one()
    assert cb1.total_value == Decimal("600.000000")
    assert cb2.total_value == Decimal("400.000000")
    assert cb1.total_value + cb2.total_value == Decimal("1000.000000")

    # 3. Purchase return 1 unit from WH1 -> total = 500.00
    l_pr = _make_ledger(db, c.id, wh1.id, prod.id, "PURCHASE_RETURN", -1, 6, 5, user.id)
    m_pr = apply_outgoing_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        new_qty=Decimal("5"),
        issued_qty=Decimal("1"),
        movement_type="PURCHASE_RETURN",
        stock_ledger_entry_id=l_pr.id,
        source_reference="PR-1",
        idempotency_key="val:test:pr1",
        actor=user,
    )
    assert m_pr is not None and m_pr.total_value == Decimal("-100.000000")
    assert cb1.total_value == Decimal("500.000000")

    # 4. Sales issue 2 units from WH1, then Sales return 1 unit at original issue cost
    l_gi = _make_ledger(db, c.id, wh1.id, prod.id, "SALES_ISSUE", -2, 5, 3, user.id)
    apply_outgoing_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        new_qty=Decimal("3"),
        issued_qty=Decimal("2"),
        movement_type="SALES_ISSUE",
        stock_ledger_entry_id=l_gi.id,
        source_reference="GI-1",
        idempotency_key="val:test:gi1",
        actor=user,
    )
    orig_cost = get_valuation_unit_cost_for_ledger_entry(
        db, company_id=c.id, stock_ledger_entry_id=l_gi.id
    )
    assert orig_cost == Decimal("100.000000")
    l_sr = _make_ledger(db, c.id, wh1.id, prod.id, "SALES_RETURN", 1, 3, 4, user.id)
    apply_incoming_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        existing_qty=Decimal("3"),
        received_qty=Decimal("1"),
        unit_cost=orig_cost,
        movement_type="SALES_RETURN",
        stock_ledger_entry_id=l_sr.id,
        source_reference="SR-1",
        idempotency_key="val:test:sr1",
        actor=user,
    )
    assert cb1.total_value == Decimal("400.000000")

    # 5. GI Reversal restores the remaining 2 issued units at exact original cost
    l_gir = _make_ledger(db, c.id, wh1.id, prod.id, "SALES_RETURN", 2, 4, 6, user.id)
    m_rev = apply_reversal_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        original_ledger_entry_id=l_gi.id,
        reversal_qty_delta=Decimal("2"),
        new_qty=Decimal("6"),
        stock_ledger_entry_id=l_gir.id,
        source_reference="GIR-1",
        idempotency_key="val:test:gir1",
        actor=user,
    )
    assert m_rev is not None and m_rev.movement_type == "REVERSAL"
    assert m_rev.total_value == Decimal("200.000000")
    assert cb1.total_value == Decimal("600.000000")
    assert cb1.average_unit_cost == Decimal("100.000000")

    # 6. Retry reversal idempotency
    m_rev_retry = apply_reversal_cost(
        db,
        company_id=c.id,
        warehouse_id=wh1.id,
        product_id=prod.id,
        original_ledger_entry_id=l_gi.id,
        reversal_qty_delta=Decimal("2"),
        new_qty=Decimal("6"),
        stock_ledger_entry_id=l_gir.id,
        source_reference="GIR-1",
        idempotency_key="val:test:gir1",
        actor=user,
    )
    assert m_rev_retry.id == m_rev.id

    # 7. Unvalued stock reversal returns None (never fabricates zero cost)
    l_unval = _make_ledger(db, c.id, wh2.id, prod.id, "PURCHASE_RECEIPT", 5, 4, 9, user.id)
    assert apply_reversal_cost(
        db,
        company_id=c.id,
        warehouse_id=wh2.id,
        product_id=prod.id,
        original_ledger_entry_id=l_unval.id,
        reversal_qty_delta=Decimal("-5"),
        new_qty=Decimal("4"),
        source_reference="GRNR-UNVAL",
        idempotency_key="val:test:unval",
        actor=user,
    ) is None
