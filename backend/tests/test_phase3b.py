import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Product,
    User,
    UserRole,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _seed(db: Session):
    pw = hash_password("Pass123!@#")
    c1 = Company(id=uuid.uuid4(), code="P3B-C1", name="P3B Co1", slug="p3b-c1", is_active=True)
    c2 = Company(id=uuid.uuid4(), code="P3B-C2", name="P3B Co2", slug="p3b-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()
    ca1 = User(id=uuid.uuid4(), email="ca1.p3b@example.com", full_name="CA1", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c1.id, is_active=True)
    ca2 = User(id=uuid.uuid4(), email="ca2.p3b@example.com", full_name="CA2", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c2.id, is_active=True)
    w1 = Warehouse(id=uuid.uuid4(), company_id=c1.id, code="P3B-W1", name="Main WH", is_active=True)
    cat_root = Category(id=uuid.uuid4(), company_id=c1.id, code="ROOT", name="Electronics", is_active=True)
    cat_child = Category(id=uuid.uuid4(), company_id=c1.id, code="CHILD", name="Laptops", is_active=True)
    cat_leaf = Category(id=uuid.uuid4(), company_id=c1.id, code="LEAF", name="Empty Cat", is_active=True)
    db.add_all([ca1, ca2, w1, cat_root, cat_child, cat_leaf])
    db.flush()
    prod = Product(id=uuid.uuid4(), company_id=c1.id, category_id=cat_child.id, sku="P3B-SKU1", name="Pro Laptop", unit_of_measure="pcs", track_batches=True, track_serials=True, track_expiry=True, is_active=True)
    db.add(prod)
    db.commit()
    return c1, c2, ca1, ca2, w1, cat_root, cat_child, cat_leaf, prod


def test_g19_hierarchical_categories_cycle_delete_and_isolation(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, _, cat_root, cat_child, cat_leaf, _ = _seed(test_db_session)
    h1 = _login(client, ca1.email)

    # Move child under root
    assert client.patch(f"/api/v1/categories/{cat_child.id}/parent", json={"parent_id": str(cat_root.id)}, headers=h1).status_code == 200

    # Block self-parenting
    assert client.patch(f"/api/v1/categories/{cat_root.id}/parent", json={"parent_id": str(cat_root.id)}, headers=h1).status_code == 400

    # Block circular hierarchy (root -> child)
    assert client.patch(f"/api/v1/categories/{cat_root.id}/parent", json={"parent_id": str(cat_child.id)}, headers=h1).status_code == 409

    # Tree contains root with nested child
    tree = client.get("/api/v1/categories/tree").json()
    root_node = next(n for n in tree if n["id"] == str(cat_root.id))
    assert [c["id"] for c in root_node["children"]] == [str(cat_child.id)]

    # Block deleting parent with children & child with product
    assert client.delete(f"/api/v1/categories/{cat_root.id}", headers=h1).status_code == 409
    assert client.delete(f"/api/v1/categories/{cat_child.id}", headers=h1).status_code == 409

    # Allow deleting empty leaf
    assert client.delete(f"/api/v1/categories/{cat_leaf.id}", headers=h1).status_code == 204

    # Cross-company isolation
    h2 = _login(client, ca2.email)
    assert client.patch(f"/api/v1/categories/{cat_root.id}/parent", json={"parent_id": None}, headers=h2).status_code == 404


def test_g20_batch_fefo_expiry_and_serial_tracking(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, w1, _, _, _, prod = _seed(test_db_session)
    h1 = _login(client, ca1.email)
    today = date.today()

    # Invalid expiry < mfg rejected
    bad = client.post("/api/v1/tracking/batches", json={
        "warehouse_id": str(w1.id),
        "product_id": str(prod.id),
        "batch_number": "B-BAD",
        "manufacturing_date": str(today),
        "expiry_date": str(today - timedelta(days=5)),
        "quantity_on_hand": "5",
    }, headers=h1)
    assert bad.status_code == 400

    # Create expired, soon-expiring, and later-expiring batches
    client.post("/api/v1/tracking/batches", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "batch_number": "B-EXP", "expiry_date": str(today - timedelta(days=1)), "quantity_on_hand": "10"}, headers=h1)
    b1 = client.post("/api/v1/tracking/batches", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "batch_number": "B-SOON", "expiry_date": str(today + timedelta(days=10)), "quantity_on_hand": "5"}, headers=h1).json()
    client.post("/api/v1/tracking/batches", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "batch_number": "B-LATER", "expiry_date": str(today + timedelta(days=60)), "quantity_on_hand": "10"}, headers=h1)

    # Duplicate batch rejected
    assert client.post("/api/v1/tracking/batches", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "batch_number": "B-SOON", "quantity_on_hand": "1"}, headers=h1).status_code == 409

    # FEFO allocates from B-SOON first (5), then B-LATER (3), skipping B-EXP
    fefo = client.get(f"/api/v1/tracking/batches/fefo?warehouse_id={w1.id}&product_id={prod.id}&required_qty=8").json()
    assert fefo["allocated_qty"] == "8.0000"
    assert [a["batch_number"] for a in fefo["allocations"]] == ["B-SOON", "B-LATER"]

    # Expiry alerts
    alerts = client.get("/api/v1/tracking/batches/expiry-alerts?days=30").json()
    assert len(alerts["expired"]) == 1 and alerts["expired"][0]["batch_number"] == "B-EXP"
    assert len(alerts["expiring_soon"]) == 1 and alerts["expiring_soon"][0]["batch_number"] == "B-SOON"

    # Prevent negative batch quantity
    assert client.patch(f"/api/v1/tracking/batches/{b1['id']}/adjust", json={"quantity_delta": "-99"}, headers=h1).status_code == 409

    # Serial uniqueness and status
    s1 = client.post("/api/v1/tracking/serials", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "batch_id": b1["id"], "serial_number": "SN-001"}, headers=h1)
    assert s1.status_code == 201
    assert client.post("/api/v1/tracking/serials", json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "serial_number": "SN-001"}, headers=h1).status_code == 409
    assert client.patch(f"/api/v1/tracking/serials/{s1.json()['id']}/status", json={"status": "ISSUED"}, headers=h1).json()["status"] == "ISSUED"

    # Cross-company isolation
    _login(client, ca2.email)
    assert client.get("/api/v1/tracking/batches").json() == []
    assert client.get("/api/v1/tracking/serials").json() == []


def test_g21_warehouse_zones_bins_stock_and_relocation(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, w1, _, _, _, prod = _seed(test_db_session)
    h1 = _login(client, ca1.email)

    zone = client.post("/api/v1/locations/zones", json={"warehouse_id": str(w1.id), "code": "ZA", "name": "Zone A"}, headers=h1).json()
    b1 = client.post("/api/v1/locations/bins", json={"warehouse_id": str(w1.id), "zone_id": zone["id"], "code": "A-01", "name": "Bin A-01"}, headers=h1).json()
    b2 = client.post("/api/v1/locations/bins", json={"warehouse_id": str(w1.id), "zone_id": zone["id"], "code": "A-02", "name": "Bin A-02"}, headers=h1).json()

    # Assign 10 units to A-01
    assert client.post("/api/v1/locations/stock/assign", json={"bin_id": b1["id"], "product_id": str(prod.id), "quantity": "10"}, headers=h1).status_code == 200

    # Block deactivating A-01 while it contains stock
    assert client.patch(f"/api/v1/locations/bins/{b1['id']}", json={"is_active": False}, headers=h1).status_code == 409

    # Block over-relocation
    assert client.post("/api/v1/locations/stock/relocate", json={"from_bin_id": b1["id"], "to_bin_id": b2["id"], "product_id": str(prod.id), "quantity": "99"}, headers=h1).status_code == 409

    # Relocate all 10 units A-01 -> A-02
    rel = client.post("/api/v1/locations/stock/relocate", json={"from_bin_id": b1["id"], "to_bin_id": b2["id"], "product_id": str(prod.id), "quantity": "10"}, headers=h1)
    assert rel.status_code == 200 and rel.json()["from_qty"] == "0.0000" and rel.json()["to_qty"] == "10.0000"

    # Now A-01 is empty and can be deactivated
    assert client.patch(f"/api/v1/locations/bins/{b1['id']}", json={"is_active": False}, headers=h1).status_code == 200

    # Cross-company isolation
    _login(client, ca2.email)
    assert client.get("/api/v1/locations/zones").json() == []
    assert client.get("/api/v1/locations/bins").json() == []
