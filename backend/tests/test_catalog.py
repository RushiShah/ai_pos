import base64

import pytest

API = "/api/v1"
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()


def make(c, name="Cola", **extra):
    r = c.post(f"{API}/products", json={"name": name, "price": "2.50", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def post(c, path, body):
    return c.post(f"{API}/{path}", json=body)


def test_create_edit_archive_restore_with_audit(signup):
    owner = signup()
    category = post(owner, "categories", {"name": "Drinks"}).json()["id"]
    brand = post(owner, "brands", {"name": "Fizz"}).json()["id"]
    p = make(owner, sku="COLA-1", barcodes=["111", "222"], category_id=category, brand_id=brand,
             tags=["cold"], attributes={"colour": "brown"}, cost="1.00")
    assert p["price"] == "2.5000" and p["cost"] == "1.0000" and p["track_stock"] is True
    r = owner.patch(f"{API}/products/{p['id']}", json={"price": "3.00"})
    assert r.status_code == 200 and r.json()["price"] == "3.0000" and r.json()["barcodes"] == ["111", "222"]
    assert owner.post(f"{API}/products/{p['id']}/archive").status_code == 200
    assert owner.get(f"{API}/products").json() == []
    assert len(owner.get(f"{API}/products?archived=true").json()) == 1
    assert owner.post(f"{API}/products/{p['id']}/restore").status_code == 200
    actions = [e["action"] for e in owner.get(f"{API}/audit?entity_type=product").json()["items"]]
    assert actions == ["product.restore", "product.archive", "product.update", "product.create"]


def test_sku_and_barcode_are_unique_within_a_business(signup):
    a, b = signup(), signup("owner@b.com")
    make(a, sku="ab-1", barcodes=["999"])
    r = post(a, "products", {"name": "Other", "sku": "AB-1"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "sku_taken"
    r = post(a, "products", {"name": "Other", "barcodes": ["999"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "barcode_taken"
    assert post(a, "products", {"name": "Twice", "barcodes": ["5", "5"]}).status_code == 422
    make(b, sku="ab-1", barcodes=["999"])


def test_search_by_name_sku_or_barcode(signup):
    owner = signup()
    make(owner, "Orange juice", sku="OJ", barcodes=["4006"])
    make(owner, "100% Apple", sku="AP")
    for query, expected in [("orange", ["Orange juice"]), ("oj", ["Orange juice"]), ("4006", ["Orange juice"]),
                            ("%", ["100% Apple"]), ("400", [])]:
        found = owner.get(f"{API}/products", params={"search": query}).json()
        assert [p["name"] for p in found] == expected, query


def test_variants_go_one_level_only(signup):
    owner = signup()
    shirt = make(owner, "Shirt")
    small = make(owner, "Shirt S", parent_id=shirt["id"], attributes={"size": "S"})
    assert post(owner, "products", {"name": "x", "parent_id": small["id"]}).status_code == 422
    assert owner.get(f"{API}/products/{shirt['id']}").json()["has_variants"] is True


@pytest.mark.parametrize("extra", [
    {"price": "5", "min_price": "6"}, {"price": "5", "max_price": "4"}, {"price": "-1"}, {"price": "1.00001"},
    {"type": "gadget"},
])
def test_invalid_products_are_refused(signup, extra):
    assert post(signup(), "products", {"name": "x", **extra}).status_code == 422


def test_bundles(signup):
    owner = signup()
    cola, crisps = make(owner), make(owner, "Crisps")
    meal = make(owner, "Meal", type="bundle", components=[{"product_id": cola["id"], "quantity": "1"},
                                                         {"product_id": crisps["id"], "quantity": "2",
                                                          "group": "side"}])
    assert meal["track_stock"] is False and len(meal["components"]) == 2
    nested = {"name": "x", "type": "bundle", "components": [{"product_id": meal["id"], "quantity": "1"}]}
    assert post(owner, "products", nested).status_code == 422
    r = owner.patch(f"{API}/products/{meal['id']}",
                    json={"components": [{"product_id": meal["id"], "quantity": "1"}]})
    assert r.status_code == 422
    assert post(owner, "products", {"name": "y", "components": [{"product_id": cola["id"], "quantity": "1"}]}
                ).status_code == 422


def test_cost_is_only_for_roles_allowed_to_see_it(signup, member):
    owner = signup()
    p = make(owner, cost="1.00")
    cashier = member(owner, "c@a.com")
    assert "cost" not in cashier.get(f"{API}/products/{p['id']}").json()
    assert "cost" not in cashier.get(f"{API}/products").json()[0]
    assert cashier.patch(f"{API}/products/{p['id']}", json={"price": "1"}).status_code == 403
    post(owner, "roles", {"name": "Peek", "permissions": ["audit.view"]})
    peek = member(owner, "p@a.com", "Peek")
    events = peek.get(f"{API}/audit?entity_type=product").json()["items"]
    assert events and all("cost" not in (e["after"] or {}) for e in events)


def test_another_business_cannot_be_referenced(signup):
    a, b = signup(), signup("owner@b.com")
    category = post(a, "categories", {"name": "Drinks"}).json()["id"]
    unit = post(a, "units", {"name": "Each", "code": "ea"}).json()["id"]
    product = make(a)
    for extra in [{"category_id": category}, {"unit_id": unit}, {"parent_id": product["id"]},
                  {"type": "bundle", "components": [{"product_id": product["id"], "quantity": "1"}]}]:
        assert post(b, "products", {"name": "x", **extra}).status_code == 404, extra
    assert b.get(f"{API}/products/{product['id']}").status_code == 404


def test_units_convert_from_a_base_unit(signup):
    owner = signup()
    each = post(owner, "units", {"name": "Each", "code": "ea"}).json()["id"]
    box = post(owner, "units", {"name": "Box", "code": "box", "base_unit_id": each, "factor": "12"})
    assert box.status_code == 201
    chained = {"name": "Pallet", "code": "pl", "base_unit_id": box.json()["id"], "factor": "4"}
    assert post(owner, "units", chained).status_code == 422
    assert post(owner, "units", {"name": "Bad", "code": "b", "base_unit_id": each}).status_code == 422


def test_image_is_checked_and_served(signup, member):
    owner, other = signup(), signup("owner@b.com")
    p = make(owner)
    url = f"{API}/products/{p['id']}/image"
    assert owner.put(url, json={"data_url": "data:image/png;base64,aGVsbG8="}).status_code == 422
    assert owner.put(url, json={"data_url": PNG}).status_code == 200
    r = owner.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert other.get(url).status_code == 404
