from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Category, Company, Product, User
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def _create_category(client: TestClient, csrf: str, name: str, code: str) -> dict:
    resp = client.post(
        "/api/v1/categories",
        json={"name": name, "code": code},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201
    return resp.json()


def test_unauthenticated_and_regular_user_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/products").status_code == 401
    assert client.post("/api/v1/products", json={}).status_code == 401

    admin_csrf = _login(client)
    create_user = client.post(
        "/api/v1/users",
        json={
            "full_name": "Regular User",
            "email": "regular@northstar-test.com",
            "password": "UserPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert create_user.status_code == 201
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})

    user_csrf = _login(client, "regular@northstar-test.com", "UserPassword123")
    assert client.get("/api/v1/products").status_code == 403
    assert (
        client.post(
            "/api/v1/products",
            json={},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_superadmin_creates_searches_filters_edits_and_toggles_products(client: TestClient) -> None:
    csrf = _login(client)
    cat_elec = _create_category(client, csrf, "Electronics", "CAT-ELEC")
    cat_pkg = _create_category(client, csrf, "Packaging", "CAT-PKG")

    # Create product with barcode and description
    p1_resp = client.post(
        "/api/v1/products",
        json={
            "name": "Barcode Scanner Pro",
            "sku": "sku-scan-01",
            "category_id": cat_elec["id"],
            "unit_of_measure": "Pieces",
            "barcode": "0123456789012",
            "description": "Wireless 2D handheld scanner.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert p1_resp.status_code == 201
    p1 = p1_resp.json()
    assert p1["sku"] == "SKU-SCAN-01"
    assert p1["barcode"] == "0123456789012"
    assert p1["category"]["id"] == cat_elec["id"]
    assert p1["description"] == "Wireless 2D handheld scanner."
    assert p1["is_active"] is True

    # Create second product without barcode (multiple NULL barcodes allowed)
    p2_resp = client.post(
        "/api/v1/products",
        json={
            "name": "Shipping Box Large",
            "sku": "SKU-BOX-L",
            "category_id": cat_pkg["id"],
            "unit_of_measure": "Box",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert p2_resp.status_code == 201
    p2 = p2_resp.json()
    assert p2["barcode"] is None

    # Create third product without barcode
    p3_resp = client.post(
        "/api/v1/products",
        json={
            "name": "Shipping Box Small",
            "sku": "SKU-BOX-S",
            "category_id": cat_pkg["id"],
            "unit_of_measure": "Box",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert p3_resp.status_code == 201

    # Search and filter
    assert len(client.get("/api/v1/products?search=scanner").json()) == 1
    assert len(client.get(f"/api/v1/products?category_id={cat_pkg['id']}").json()) == 2

    # Edit product including description
    edit_resp = client.put(
        f"/api/v1/products/{p1['id']}",
        json={
            "name": "Barcode Scanner Ultra",
            "sku": "SKU-SCAN-01",
            "category_id": cat_elec["id"],
            "unit_of_measure": "Pieces",
            "barcode": "0123456789012",
            "description": "Updated cradle-charging wireless scanner.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["name"] == "Barcode Scanner Ultra"
    assert edit_resp.json()["description"] == "Updated cradle-charging wireless scanner."

    # Deactivate and filter by status
    deact = client.patch(
        f"/api/v1/products/{p1['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
    assert len(client.get("/api/v1/products?is_active=false").json()) == 1
    assert len(client.get("/api/v1/products?is_active=true").json()) == 2

    # No DELETE endpoint exists
    assert (
        client.delete(
            f"/api/v1/products/{p1['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 405
    )


def test_duplicate_sku_and_barcode_and_validation(client: TestClient) -> None:
    csrf = _login(client)
    cat = _create_category(client, csrf, "Hardware", "CAT-HW")

    created = client.post(
        "/api/v1/products",
        json={
            "name": "Steel Bolt",
            "sku": "SKU-BOLT-1",
            "category_id": cat["id"],
            "unit_of_measure": "Box",
            "barcode": "999888777666",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert created.status_code == 201

    # Duplicate SKU -> 409
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Duplicate SKU",
                "sku": "sku-bolt-1",
                "category_id": cat["id"],
                "unit_of_measure": "Box",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 409
    )

    # Duplicate barcode -> 409
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Duplicate Barcode",
                "sku": "SKU-BOLT-2",
                "category_id": cat["id"],
                "unit_of_measure": "Box",
                "barcode": "999888777666",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 409
    )

    # Blank name / invalid SKU / blank unit -> 422
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "   ",
                "sku": "SKU-OK",
                "category_id": cat["id"],
                "unit_of_measure": "Pieces",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Bad SKU",
                "sku": "SKU 01!",
                "category_id": cat["id"],
                "unit_of_measure": "Pieces",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Missing Unit",
                "sku": "SKU-UNIT",
                "category_id": cat["id"],
                "unit_of_measure": "   ",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_inactive_category_rejected_for_new_product_but_preserved_on_existing_edit(
    client: TestClient,
) -> None:
    csrf = _login(client)
    cat_a = _create_category(client, csrf, "Category A", "CAT-A")
    cat_b = _create_category(client, csrf, "Category B", "CAT-B")

    # Create product under active Category A
    p_resp = client.post(
        "/api/v1/products",
        json={
            "name": "Existing Item",
            "sku": "SKU-EXIST-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Pieces",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert p_resp.status_code == 201
    product_id = p_resp.json()["id"]

    # Deactivate Category A
    assert (
        client.patch(
            f"/api/v1/categories/{cat_a['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    # New product cannot use inactive Category A -> 400
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Blocked New Item",
                "sku": "SKU-BLOCK-1",
                "category_id": cat_a["id"],
                "unit_of_measure": "Pieces",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 400
    )

    # Editing existing product while keeping Category A succeeds (relationship preserved)
    keep_resp = client.put(
        f"/api/v1/products/{product_id}",
        json={
            "name": "Existing Item Renamed",
            "sku": "SKU-EXIST-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Kg",
            "description": "Kept existing inactive category.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert keep_resp.status_code == 200
    assert keep_resp.json()["category"]["id"] == cat_a["id"]
    assert keep_resp.json()["category"]["is_active"] is False

    # Reassigning to active Category B works
    move_resp = client.put(
        f"/api/v1/products/{product_id}",
        json={
            "name": "Existing Item Moved",
            "sku": "SKU-EXIST-1",
            "category_id": cat_b["id"],
            "unit_of_measure": "Kg",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert move_resp.status_code == 200
    assert move_resp.json()["category"]["id"] == cat_b["id"]


def test_cross_company_isolation_for_products_and_categories(
    client: TestClient, test_db_session: Session
) -> None:
    other_company = Company(name="Other Corp", slug="other-corp", is_active=True)
    test_db_session.add(other_company)
    test_db_session.flush()

    other_admin = User(
        company_id=other_company.id,
        email="owner@other-corp.com",
        full_name="Other Owner",
        password_hash=hash_password("OtherOwner123"),
        role="superadmin",
        is_active=True,
    )
    other_cat = Category(
        company_id=other_company.id,
        name="Other Cat",
        code="CAT-OTHER",
        is_active=True,
    )
    test_db_session.add_all([other_admin, other_cat])
    test_db_session.flush()

    other_prod = Product(
        company_id=other_company.id,
        category_id=other_cat.id,
        name="Other Product",
        sku="SKU-SHARED",
        unit_of_measure="Pieces",
        barcode="111222333444",
        is_active=True,
    )
    test_db_session.add(other_prod)
    test_db_session.commit()

    csrf = _login(client)
    own_cat = _create_category(client, csrf, "Own Cat", "CAT-OWN")

    # Cannot reference another company's category -> 404
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Cross Company Cat",
                "sku": "SKU-CROSS",
                "category_id": str(other_cat.id),
                "unit_of_measure": "Pieces",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )

    # Same SKU & barcode allowed in own company
    own_prod = client.post(
        "/api/v1/products",
        json={
            "name": "Own Product",
            "sku": "SKU-SHARED",
            "category_id": own_cat["id"],
            "unit_of_measure": "Pieces",
            "barcode": "111222333444",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert own_prod.status_code == 201

    # List excludes other company's product
    listed = client.get("/api/v1/products").json()
    assert len(listed) == 1
    assert listed[0]["id"] != str(other_prod.id)

    # Cannot edit or toggle other company's product -> 404
    assert (
        client.put(
            f"/api/v1/products/{other_prod.id}",
            json={
                "name": "Tampered",
                "sku": "SKU-SHARED",
                "category_id": own_cat["id"],
                "unit_of_measure": "Pieces",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/products/{other_prod.id}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )


def test_generate_sku_format_uniqueness_and_no_product_created(client: TestClient) -> None:
    csrf = _login(client)
    cat = _create_category(client, csrf, "Electronics", "CAT-ELEC")

    # Repeated generation yields distinct valid SKUs matching SP-CATELEC-XXXXXX
    generated: set[str] = set()
    for _ in range(5):
        resp = client.post(
            "/api/v1/products/generate-sku",
            json={"category_id": cat["id"]},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 200
        sku = resp.json()["sku"]
        assert sku.startswith("SP-CATELEC-")
        assert len(sku.split("-")[-1]) == 6
        generated.add(sku)
    assert len(generated) == 5

    # Generating SKUs without a category falls back to SP-GEN-XXXXXX
    gen_resp = client.post(
        "/api/v1/products/generate-sku",
        json={},
        headers={"X-CSRF-Token": csrf},
    )
    assert gen_resp.status_code == 200
    assert gen_resp.json()["sku"].startswith("SP-GEN-")

    # Generating SKUs must NOT create any product records
    assert len(client.get("/api/v1/products").json()) == 0


def test_generate_sku_respects_company_isolation_and_permissions(
    client: TestClient, test_db_session: Session
) -> None:
    # Unauthenticated -> 401
    assert client.post("/api/v1/products/generate-sku", json={}).status_code == 401

    other_company = Company(name="Second Co", slug="second-co", is_active=True)
    test_db_session.add(other_company)
    test_db_session.flush()
    other_cat = Category(
        company_id=other_company.id,
        name="Other Cat",
        code="CAT-ISO",
        is_active=True,
    )
    test_db_session.add(other_cat)
    test_db_session.commit()

    csrf = _login(client)
    # Cross-company category reference rejected -> 404
    assert (
        client.post(
            "/api/v1/products/generate-sku",
            json={"category_id": str(other_cat.id)},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )

    # Regular user cannot generate SKU -> 403
    client.post(
        "/api/v1/users",
        json={
            "full_name": "Standard User",
            "email": "std@northstar-test.com",
            "password": "UserPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    user_csrf = _login(client, "std@northstar-test.com", "UserPassword123")
    assert (
        client.post(
            "/api/v1/products/generate-sku",
            json={},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )
