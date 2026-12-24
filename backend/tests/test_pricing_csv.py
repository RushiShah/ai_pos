from datetime import datetime, timedelta, timezone

API = "/api/v1"


def product(c, name="Cola", **extra):
    r = c.post(f"{API}/products", json={"name": name, "price": "10", **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def price_list(c, name, prices, **extra):
    r = c.post(f"{API}/price-lists", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    id = r.json()["id"]
    r = c.put(f"{API}/price-lists/{id}/prices", json=prices)
    assert r.status_code == 200, r.text
    return id


def price(c, product_id, **params):
    return c.get(f"{API}/products/{product_id}/price", params=params).json()["price"]


def test_most_specific_current_list_wins(signup):
    owner = signup()
    p = product(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    now = datetime.now(timezone.utc)

    def one(value, quantity="1"):
        return [{"product_id": p, "min_quantity": quantity, "price": value}]

    assert price(owner, p) == "10.0000"
    price_list(owner, "General", one("9") + one("8", "12"))
    price_list(owner, "Old", one("1"), ends_at=(now - timedelta(days=1)).isoformat())
    price_list(owner, "Later", one("2"), starts_at=(now + timedelta(days=1)).isoformat())
    assert price(owner, p) == "9.0000"
    assert price(owner, p, quantity="12") == "8.0000"
    price_list(owner, "Branch", one("7"), branch_id=branch)
    assert price(owner, p, branch_id=branch) == "7.0000"
    price_list(owner, "Trade", one("6"), customer_group="trade")
    assert price(owner, p, branch_id=branch, customer_group="trade") == "6.0000"
    assert price(owner, p) == "9.0000"


def test_list_prices_respect_limits_and_appear_in_history(signup):
    owner = signup()
    p = product(owner, min_price="5")
    id = price_list(owner, "Promo", [{"product_id": p, "price": "6"}])
    r = owner.put(f"{API}/price-lists/{id}/prices", json=[{"product_id": p, "price": "4"}])
    assert r.status_code == 422
    owner.patch(f"{API}/products/{p}", json={"price": "11"})
    history = owner.get(f"{API}/products/{p}/price-history").json()
    assert [(h["source"], h["price"]) for h in history] == [
        ("Base price", "11.0000"), ("Promo", "6.0000"), ("Base price", "10.0000")]


def test_price_list_cannot_use_another_business(signup):
    a, b = signup(), signup("owner@b.com")
    p = product(a)
    branch = a.get(f"{API}/branches").json()[0]["id"]
    assert b.post(f"{API}/price-lists", json={"name": "x", "branch_id": branch}).status_code == 404
    id = b.post(f"{API}/price-lists", json={"name": "y"}).json()["id"]
    assert b.put(f"{API}/price-lists/{id}/prices", json=[{"product_id": p, "price": "1"}]).status_code == 404


def load(c, csv, dry_run=False):
    return c.post(f"{API}/products/import", json={"csv": csv, "dry_run": dry_run})


def test_import_creates_and_updates_by_sku(signup):
    owner = signup()
    csv = "sku,name,price,cost,category,barcodes,tags\nA1,Apple,1.50,1,Fruit,111;112,fresh\nB1,Banana,2,,Fruit,,\n"
    assert load(owner, csv, dry_run=True).json() == {"created": 2, "updated": 0}
    assert owner.get(f"{API}/products").json() == []
    assert load(owner, csv).json() == {"created": 2, "updated": 0}
    assert load(owner, "sku,name,price\na1,Apple,1.75\n").json() == {"created": 0, "updated": 1}
    apple = owner.get(f"{API}/products", params={"search": "A1"}).json()[0]
    assert (apple["price"], apple["cost"], apple["barcodes"]) == ("1.7500", "1.0000", ["111", "112"])
    assert len(owner.get(f"{API}/categories").json()) == 1


def test_one_bad_row_imports_nothing_and_is_named(signup):
    owner = signup()
    r = load(owner, "sku,name,price,category\nA1,Apple,1,Fruit\nB1,,2,Fruit\nC1,Cherry,abc,Fruit\n")
    assert r.status_code == 422 and r.json()["error"]["code"] == "import_failed"
    assert [e["row"] for e in r.json()["error"]["details"]["errors"]] == [3, 4]
    assert owner.get(f"{API}/products").json() == []
    assert owner.get(f"{API}/categories").json() == []
    assert load(owner, "nom,price\nx,1\n").status_code == 422


def test_export_is_safe_for_spreadsheets_and_hides_cost(signup, member):
    owner = signup()
    product(owner, "=HYPERLINK(1)", sku="X", cost="3")
    text = owner.get(f"{API}/products/export").text
    assert "'=HYPERLINK(1)" in text and "3.0000" in text
    post = owner.post(f"{API}/roles", json={"name": "Lister", "permissions": ["products.view", "products.export"]})
    assert post.status_code == 201
    lister = member(owner, "l@a.com", "Lister")
    text = lister.get(f"{API}/products/export").text
    assert "cost" not in text and "3.0000" not in text
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/products/export").status_code == 403
