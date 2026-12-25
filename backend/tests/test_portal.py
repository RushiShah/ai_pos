from fastapi.testclient import TestClient

from tests.pos_helpers import API, product
from tests.test_purchasing import order, shop
from tests.test_services import get, post


def portal(app, token):
    c = TestClient(app)
    c.headers["X-Portal-Token"] = token
    return c


def test_a_wholesale_customer_orders_and_sees_only_their_own_account(signup, app, member):
    owner = signup()
    post(owner, "/modules/wholesale/activate")
    item = product(owner, "Rice sack", "100", sku="RICE")
    buyer = post(owner, "/customers", {"name": "Corner Shop", "price_group": "trade"}, 201)
    other = post(owner, "/customers", {"name": "Other Shop"}, 201)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    body = {"kind": "customer", "subject_id": buyer["id"], "branch_id": branch}
    assert member(owner, "c@a.com").post(f"{API}/portal-links", json=body | {"kind": "supplier"}).status_code == 403
    link = post(owner, "/portal-links", body, 201)
    guest = portal(app, link["token"])
    assert get(guest, "/portal/me") == {"kind": "customer", "business": "Acme", "name": "Corner Shop", "currency": "KES"}
    [row] = get(guest, "/portal/products")
    assert (row["name"], row["price"]) == ("Rice sack", "100.00") and "cost" not in row
    placed = post(guest, "/portal/orders", {"lines": [{"product_id": item["id"], "quantity": "5"}]}, 201)
    assert placed["total"] == "500.00" and placed["status"] == "open"
    assert [o["number"] for o in get(guest, "/portal/orders")] == [placed["number"]]
    assert get(guest, "/portal/statement")["balance"] == "0.00"
    theirs = portal(app, post(owner, "/portal-links", body | {"subject_id": other["id"]}, 201)["token"])
    assert get(theirs, "/portal/orders") == []
    assert guest.get(f"{API}/portal/purchase-orders").status_code == 403
    assert guest.get(f"{API}/customers").status_code == 401  # a portal link opens nothing else
    post(owner, f"/portal-links/{link['id']}/revoke")
    assert guest.get(f"{API}/portal/me").status_code == 401
    assert portal(app, "nonsense").get(f"{API}/portal/me").status_code == 401


def test_a_supplier_sees_their_orders_and_promises_a_date(signup, app):
    owner, item, warehouse, supplier = shop(signup)
    po = order(owner, item, warehouse, supplier)
    link = post(owner, "/portal-links", {"kind": "supplier", "subject_id": supplier}, 201)
    guest = portal(app, link["token"])
    assert get(guest, "/portal/purchase-orders") == []  # not approved yet, so not theirs to see
    post(owner, f"/purchase-orders/{po['id']}/approve")
    [seen] = get(guest, "/portal/purchase-orders")
    assert seen["number"] == "PO-000001" and seen["lines"][0]["quantity"] == "10"
    post(guest, f"/portal/purchase-orders/{po['id']}/expected", {"expected_on": "2027-02-01"})
    assert get(owner, "/purchase-orders")[0]["expected_on"] == "2027-02-01"
    assert guest.get(f"{API}/portal/products").status_code == 403
