import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Customer,
    Product,
    Supplier,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    csrf = resp.json()["csrf_token"]
    return {"X-CSRF-Token": csrf}


def _seed_pagination_world(db: Session):
    pw = hash_password("Pass123!@#")
    c1 = Company(id=uuid.uuid4(), code="PG-C1", name="Alpha Corp", slug="pg-c1", is_active=True)
    c2 = Company(id=uuid.uuid4(), code="PG-C2", name="Beta Corp", slug="pg-c2", is_active=True)
    c3 = Company(id=uuid.uuid4(), code="PG-C3", name="Gamma Corp", slug="pg-c3", is_active=False)
    db.add_all([c1, c2, c3])
    db.flush()

    sa = User(
        id=uuid.uuid4(),
        email="sa.page@example.com",
        full_name="SA Page",
        password_hash=pw,
        role=UserRole.SUPERADMIN.value,
        company_id=None,
        is_active=True,
    )
    ca1 = User(
        id=uuid.uuid4(),
        email="ca1.page@example.com",
        full_name="CA1 Page",
        password_hash=pw,
        role=UserRole.COMPANY_ADMIN.value,
        company_id=c1.id,
        is_active=True,
    )
    ca2 = User(
        id=uuid.uuid4(),
        email="ca2.page@example.com",
        full_name="CA2 Page",
        password_hash=pw,
        role=UserRole.COMPANY_ADMIN.value,
        company_id=c2.id,
        is_active=True,
    )
    wm1 = User(
        id=uuid.uuid4(),
        email="wm1.page@example.com",
        full_name="WM1 Page",
        password_hash=pw,
        role=UserRole.WAREHOUSE_MANAGER.value,
        company_id=c1.id,
        is_active=True,
    )
    st1 = User(
        id=uuid.uuid4(),
        email="st1.page@example.com",
        full_name="ST1 Page",
        password_hash=pw,
        role=UserRole.WAREHOUSE_STAFF.value,
        company_id=c1.id,
        is_active=True,
    )
    db.add_all([sa, ca1, ca2, wm1, st1])
    db.flush()

    # Warehouses for C1 (3) and C2 (1)
    whs_c1 = [
        Warehouse(id=uuid.uuid4(), company_id=c1.id, code=f"C1-W{i}", name=f"Alpha WH {i}", is_active=(i != 3))
        for i in range(1, 4)
    ]
    wh_c2 = Warehouse(id=uuid.uuid4(), company_id=c2.id, code="C2-W1", name="Beta WH 1", is_active=True)
    db.add_all([*whs_c1, wh_c2])
    db.flush()

    db.add(UserWarehouseAssignment(user_id=wm1.id, warehouse_id=whs_c1[0].id))
    db.add(UserWarehouseAssignment(user_id=st1.id, warehouse_id=whs_c1[0].id))

    # Categories for C1 (5) and C2 (1)
    cats_c1 = [
        Category(id=uuid.uuid4(), company_id=c1.id, code=f"CAT-{i}", name=f"Category {i}", is_active=(i != 5))
        for i in range(1, 6)
    ]
    cat_c2 = Category(id=uuid.uuid4(), company_id=c2.id, code="C2-CAT", name="Beta Cat", is_active=True)
    db.add_all([*cats_c1, cat_c2])
    db.flush()

    # Products for C1 (5) and C2 (2)
    prods_c1 = [
        Product(
            id=uuid.uuid4(),
            company_id=c1.id,
            category_id=cats_c1[0].id,
            sku=f"SKU-{i:02d}",
            name=f"Widget {i}",
            unit_of_measure="pcs",
            is_active=(i != 5),
        )
        for i in range(1, 6)
    ]
    prods_c2 = [
        Product(
            id=uuid.uuid4(),
            company_id=c2.id,
            category_id=cat_c2.id,
            sku=f"B-SKU-{i}",
            name=f"Beta Widget {i}",
            unit_of_measure="pcs",
            is_active=True,
        )
        for i in range(1, 3)
    ]
    db.add_all([*prods_c1, *prods_c2])

    # Suppliers for C1 (4) and C2 (1)
    sups_c1 = [
        Supplier(id=uuid.uuid4(), company_id=c1.id, code=f"SUP-{i}", name=f"Supplier {i}", is_active=(i != 4))
        for i in range(1, 5)
    ]
    sup_c2 = Supplier(id=uuid.uuid4(), company_id=c2.id, code="B-SUP-1", name="Beta Supplier", is_active=True)
    db.add_all([*sups_c1, sup_c2])

    # Customers for C1 (4) and C2 (1)
    cus_c1 = [
        Customer(id=uuid.uuid4(), company_id=c1.id, code=f"CUS-{i}", name=f"Customer {i}", is_active=(i != 4))
        for i in range(1, 5)
    ]
    cus_c2 = Customer(id=uuid.uuid4(), company_id=c2.id, code="B-CUS-1", name="Beta Customer", is_active=True)
    db.add_all([*cus_c1, cus_c2])

    db.commit()
    return c1, c2, sa, ca1, wm1, st1, whs_c1, cats_c1


def test_master_data_pagination_boundaries_and_company_isolation(
    client: TestClient, test_db_session: Session
):
    c1, c2, sa, ca1, wm1, st1, whs_c1, _ = _seed_pagination_world(test_db_session)

    # Company Admin 1 sees ONLY C1 records (5 products, paginated 2 per page -> 3 pages)
    _login(client, ca1.email)
    p1 = client.get(f"/api/v1/products/paginated?page=1&page_size=2&sort_by=sku&sort_dir=asc&company_id={c2.id}")
    assert p1.status_code == 200
    d1 = p1.json()
    assert d1["total"] == 5
    assert d1["total_pages"] == 3
    assert [x["sku"] for x in d1["items"]] == ["SKU-01", "SKU-02"]

    p2 = client.get("/api/v1/products/paginated?page=2&page_size=2&sort_by=sku&sort_dir=asc")
    assert p2.status_code == 200
    assert [x["sku"] for x in p2.json()["items"]] == ["SKU-03", "SKU-04"]

    p3 = client.get("/api/v1/products/paginated?page=3&page_size=2&sort_by=sku&sort_dir=asc")
    assert p3.status_code == 200
    assert [x["sku"] for x in p3.json()["items"]] == ["SKU-05"]

    # Active filter applied before counting
    active_prods = client.get("/api/v1/products/paginated?is_active=true&page=1&page_size=10").json()
    assert active_prods["total"] == 4

    # Search filter applied before counting
    searched = client.get("/api/v1/products/paginated?search=Widget 3&page=1&page_size=10").json()
    assert searched["total"] == 1
    assert searched["items"][0]["sku"] == "SKU-03"

    # Categories, suppliers, customers paginated and isolated
    cats = client.get("/api/v1/categories/paginated?page=1&page_size=2&sort_by=code&sort_dir=asc").json()
    assert cats["total"] == 5 and cats["total_pages"] == 3 and len(cats["items"]) == 2

    sups = client.get("/api/v1/suppliers/paginated?page=1&page_size=2&sort_by=code&sort_dir=asc").json()
    assert sups["total"] == 4 and sups["total_pages"] == 2 and len(sups["items"]) == 2

    cus = client.get("/api/v1/customers/paginated?page=1&page_size=3&sort_by=code&sort_dir=asc").json()
    assert cus["total"] == 4 and cus["total_pages"] == 2 and len(cus["items"]) == 3

    # Non-superadmin blocked from /companies/paginated
    assert client.get("/api/v1/companies/paginated").status_code == 403

    # Warehouse Manager sees ONLY assigned warehouse (1 of 3 in C1) before counting
    _login(client, wm1.email)
    wm_wh = client.get("/api/v1/warehouses/paginated?page=1&page_size=10").json()
    assert wm_wh["total"] == 1
    assert wm_wh["items"][0]["id"] == str(whs_c1[0].id)

    # Warehouse Staff blocked from users and suppliers paginated endpoints
    _login(client, st1.email)
    assert client.get("/api/v1/users/paginated").status_code == 403
    assert client.get("/api/v1/suppliers/paginated").status_code == 403

    # Superadmin sees all companies paginated and filtered (use search to isolate from fixture default company)
    _login(client, sa.email)
    comps = client.get("/api/v1/companies/paginated?search=PG-C&page=1&page_size=2&sort_by=code&sort_dir=asc").json()
    assert comps["total"] == 3 and comps["total_pages"] == 2 and len(comps["items"]) == 2
    active_comps = client.get("/api/v1/companies/paginated?search=PG-C&is_active=true&page=1&page_size=10").json()
    assert active_comps["total"] == 2

    # Superadmin sees all users paginated with deterministic page boundaries
    u1 = client.get("/api/v1/users/paginated?search=.page@example.com&page=1&page_size=2&sort_by=email&sort_dir=asc").json()
    u2 = client.get("/api/v1/users/paginated?search=.page@example.com&page=2&page_size=2&sort_by=email&sort_dir=asc").json()
    assert u1["total"] == 5 and u1["total_pages"] == 3
    ids1 = {x["id"] for x in u1["items"]}
    ids2 = {x["id"] for x in u2["items"]}
    assert ids1.isdisjoint(ids2)
