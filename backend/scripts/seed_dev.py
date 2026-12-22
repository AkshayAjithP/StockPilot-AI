"""Idempotent local development seed script for StockPilot AI.

STRICTLY FOR LOCAL DEVELOPMENT ONLY.
Refuses to run against non-local database hosts (e.g. Neon, Cloud SQL).
Never reuses production credentials or resets existing databases.
"""

from datetime import datetime, timezone
from decimal import Decimal
import sys
from urllib.parse import urlparse

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_session_factory
from app.models import (
    Category,
    Company,
    CompanySettings,
    Customer,
    InventoryBalance,
    Product,
    Supplier,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.inventory_service import create_opening_stock

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "postgres", "host.docker.internal"}

DEV_SUPERADMIN_EMAIL = "admin@stockpilot-dev.com"
DEV_SUPERADMIN_PASSWORD = "DevAdmin!2026"

DEV_COMPANY_ADMIN_EMAIL = "companyadmin@stockpilot-dev.com"
DEV_COMPANY_ADMIN_PASSWORD = "DevCompany!2026"

DEV_MANAGER_EMAIL = "manager@stockpilot-dev.com"
DEV_MANAGER_PASSWORD = "DevManager!2026"

DEV_STAFF_EMAIL = "staff@stockpilot-dev.com"
DEV_STAFF_PASSWORD = "DevStaff!2026"


def _assert_local_db() -> str:
    settings = get_settings()
    if settings.environment == "production":
        raise RuntimeError("Refusing to run dev seed when ENVIRONMENT=production.")
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")
    parsed = urlparse(settings.database_url)
    host = (parsed.hostname or "").strip().lower()
    if not parsed.scheme.startswith("sqlite") and host not in _LOCAL_HOSTS:
        raise RuntimeError(
            f"Refusing to run dev seed against non-local host '{host or 'unknown'}'."
        )
    return host or "sqlite"


def seed_development_data() -> None:
    host = _assert_local_db()
    session_factory = get_session_factory()
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        # 1. Super Admin (company_id = NULL)
        superadmin = db.scalar(select(User).where(User.email == DEV_SUPERADMIN_EMAIL))
        if superadmin is None:
            superadmin = User(
                company_id=None,
                email=DEV_SUPERADMIN_EMAIL,
                full_name="Dev Super Admin",
                password_hash=hash_password(DEV_SUPERADMIN_PASSWORD),
                role=UserRole.SUPERADMIN.value,
                is_active=True,
            )
            db.add(superadmin)
            db.flush()

        # 2. Dev Company
        company = db.scalar(select(Company).where(Company.code == "DEVCO"))
        if company is None:
            company = Company(
                code="DEVCO",
                name="Northstar Dev Logistics",
                slug="northstar-dev-logistics",
                email="ops@stockpilot-dev.com",
                city="Bengaluru",
                state="Karnataka",
                country="India",
                is_active=True,
            )
            db.add(company)
            db.flush()

        # 3. Warehouses
        wh1 = db.scalar(
            select(Warehouse).where(Warehouse.company_id == company.id, Warehouse.code == "WH-DEV-01")
        )
        if wh1 is None:
            wh1 = Warehouse(
                company_id=company.id,
                code="WH-DEV-01",
                name="Main Dev Hub",
                address="12 Tech Park Road, Bengaluru",
                description="Primary local development warehouse.",
                is_active=True,
            )
            db.add(wh1)
            db.flush()

        wh2 = db.scalar(
            select(Warehouse).where(Warehouse.company_id == company.id, Warehouse.code == "WH-DEV-02")
        )
        if wh2 is None:
            wh2 = Warehouse(
                company_id=company.id,
                code="WH-DEV-02",
                name="East Dev Depot",
                address="44 Industrial Layout, Chennai",
                description="Secondary local development warehouse.",
                is_active=True,
            )
            db.add(wh2)
            db.flush()

        # 4. Company Admin, Warehouse Manager, Warehouse Staff
        def _ensure_user(email: str, full_name: str, password: str, role: str) -> User:
            existing = db.scalar(select(User).where(User.email == email))
            if existing is not None:
                return existing
            u = User(
                company_id=company.id,
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
            db.add(u)
            db.flush()
            return u

        company_admin = _ensure_user(
            DEV_COMPANY_ADMIN_EMAIL,
            "Dev Company Admin",
            DEV_COMPANY_ADMIN_PASSWORD,
            UserRole.COMPANY_ADMIN.value,
        )
        manager = _ensure_user(
            DEV_MANAGER_EMAIL,
            "Dev Warehouse Manager",
            DEV_MANAGER_PASSWORD,
            UserRole.WAREHOUSE_MANAGER.value,
        )
        staff = _ensure_user(
            DEV_STAFF_EMAIL,
            "Dev Warehouse Staff",
            DEV_STAFF_PASSWORD,
            UserRole.WAREHOUSE_STAFF.value,
        )

        # Warehouse assignments (idempotent)
        for user_obj, wh_obj in [(manager, wh1), (manager, wh2), (staff, wh1)]:
            exists = db.scalar(
                select(UserWarehouseAssignment).where(
                    UserWarehouseAssignment.user_id == user_obj.id,
                    UserWarehouseAssignment.warehouse_id == wh_obj.id,
                )
            )
            if exists is None:
                db.add(
                    UserWarehouseAssignment(
                        user_id=user_obj.id,
                        warehouse_id=wh_obj.id,
                    )
                )

        # 5. Company Settings
        settings_row = db.scalar(
            select(CompanySettings).where(CompanySettings.company_id == company.id)
        )
        if settings_row is None:
            db.add(
                CompanySettings(
                    company_id=company.id,
                    base_currency="INR",
                    timezone="Asia/Kolkata",
                    fiscal_year_start_month=4,
                    default_warehouse_id=wh1.id,
                    negative_stock_policy="BLOCK",
                    purchase_order_prefix="PO",
                    sales_order_prefix="SO",
                    stock_transfer_prefix="TR",
                )
            )

        # 6. Categories, Products, Supplier, Customer
        cat_elec = db.scalar(
            select(Category).where(Category.company_id == company.id, Category.code == "ELEC")
        )
        if cat_elec is None:
            cat_elec = Category(
                company_id=company.id,
                code="ELEC",
                name="Electronics",
                description="Sensors, controllers, and hardware components.",
                is_active=True,
            )
            db.add(cat_elec)
            db.flush()

        cat_pack = db.scalar(
            select(Category).where(Category.company_id == company.id, Category.code == "PACK")
        )
        if cat_pack is None:
            cat_pack = Category(
                company_id=company.id,
                code="PACK",
                name="Packaging",
                description="Shipping boxes, tape, and protective materials.",
                is_active=True,
            )
            db.add(cat_pack)
            db.flush()

        def _ensure_product(sku: str, name: str, cat: Category, uom: str) -> Product:
            p = db.scalar(
                select(Product).where(Product.company_id == company.id, Product.sku == sku)
            )
            if p is None:
                p = Product(
                    company_id=company.id,
                    category_id=cat.id,
                    sku=sku,
                    name=name,
                    unit_of_measure=uom,
                    is_active=True,
                )
                db.add(p)
                db.flush()
            return p

        p1 = _ensure_product("SP-ELEC-000001", "Barcode Scanner Pro", cat_elec, "pcs")
        p2 = _ensure_product("SP-ELEC-000002", "Thermal Label Printer", cat_elec, "unit")
        p3 = _ensure_product("SP-PACK-000001", "Corrugated Shipping Box", cat_pack, "box")

        if db.scalar(select(Supplier).where(Supplier.company_id == company.id, Supplier.code == "SUP-DEV-01")) is None:
            db.add(
                Supplier(
                    company_id=company.id,
                    code="SUP-DEV-01",
                    name="Apex Hardware Supplies",
                    contact_person="Riya Menon",
                    email="riya@apex-supplies.example.com",
                    city="Mumbai",
                    state="Maharashtra",
                    country="India",
                    is_active=True,
                )
            )

        if db.scalar(select(Customer).where(Customer.company_id == company.id, Customer.code == "CUS-DEV-01")) is None:
            db.add(
                Customer(
                    company_id=company.id,
                    code="CUS-DEV-01",
                    name="Metro Retail Group",
                    contact_person="Arjun Nair",
                    email="arjun@metro-retail.example.com",
                    is_active=True,
                )
            )

        db.commit()

        # 7. Opening stock (idempotent per warehouse/product)
        opening_items = [
            (wh1.id, p1.id, Decimal("45"), Decimal("10")),
            (wh1.id, p2.id, Decimal("8"), Decimal("10")),   # Low stock
            (wh1.id, p3.id, Decimal("220"), Decimal("50")),
            (wh2.id, p1.id, Decimal("12"), Decimal("10")),
            (wh2.id, p3.id, Decimal("0"), Decimal("20")),   # Out of stock edge case skipped if 0
        ]
        for wh_id, prod_id, qty, threshold in opening_items:
            bal = db.scalar(
                select(InventoryBalance).where(
                    InventoryBalance.company_id == company.id,
                    InventoryBalance.warehouse_id == wh_id,
                    InventoryBalance.product_id == prod_id,
                )
            )
            if bal is None and qty > 0:
                create_opening_stock(
                    db,
                    actor=company_admin,
                    company_id=company.id,
                    warehouse_id=wh_id,
                    product_id=prod_id,
                    quantity=qty,
                    transaction_date=now,
                    remarks="Local development seed opening stock",
                    idempotency_key=f"dev-seed-open-{wh_id}-{prod_id}",
                )
                bal = db.scalar(
                    select(InventoryBalance).where(
                        InventoryBalance.company_id == company.id,
                        InventoryBalance.warehouse_id == wh_id,
                        InventoryBalance.product_id == prod_id,
                    )
                )
            if bal is not None and bal.low_stock_threshold == 0 and threshold > 0:
                bal.low_stock_threshold = threshold
                db.commit()

    print(f"Development seed completed safely on local host '{host}'.")


if __name__ == "__main__":
    try:
        seed_development_data()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
