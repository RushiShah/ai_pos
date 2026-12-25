"""Pharmacy (restricted goods, recall) and wholesale (minimums, terms, part delivery)."""
from datetime import date, timedelta

from app.core.ids import new_id
from tests.pos_helpers import API, enrol, pay, product, sale, set_till_pin, submit

TODAY = date.today()


def post(c, path, body=None, status=200):
    r = c.post(f"{API}{path}", json=body or {})
    assert r.status_code == status, r.text
    return r.json()


def get(c, path, **params):
    r = c.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def setup(signup, app, module):
    owner = signup()
    set_till_pin(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    till = enrol(owner, app)
    post(owner, f"/modules/{module}/activate")
    return owner, till, branch


def warehouses(owner):
    return {w["purpose"]: w["id"] for w in owner.get(f"{API}/warehouses").json()}


def receive(owner, item, quantity, batch, expiry_days):
    post(owner, "/stock/movements", {"product_id": item["id"], "warehouse_id": warehouses(owner)["sellable"],
                                     "kind": "receive", "quantity": quantity, "reason": "Delivery", "batch": batch,
                                     "expiry": str(TODAY + timedelta(days=expiry_days))}, 201)


def test_a_recalled_batch_is_set_aside_and_never_picked(signup, app):
    owner, till, _ = setup(signup, app, "pharmacy")
    syrup = product(owner, "Syrup", track_stock=True, tracking="batch")
    receive(owner, syrup, "5", "BAD", 30)
    receive(owner, syrup, "5", "GOOD", 90)
    batches = {b["code"]: b["id"] for b in get(owner, "/stock/batches")}
    recall = post(owner, "/pharmacy/recalls", {"batch_id": batches["BAD"], "reason": "Contamination"}, 201)
    assert recall["moved"] == "5"
    post(owner, "/pharmacy/recalls", {"batch_id": batches["BAD"], "reason": "Again"}, 409)
    assert submit(till, sale(till, owner, syrup, quantity="2")).json()["flags"] == []
    held = {(b["code"]): b["on_hand"] for b in get(owner, "/stock/batches")}
    assert held["GOOD"] == "3" and held["BAD"] == "5"  # still counted, but in quarantine
    levels = {(x["warehouse_id"]): x["on_hand"] for x in get(owner, "/stock/levels") if x["product_id"] == syrup["id"]}
    assert levels[warehouses(owner)["quarantine"]] == "5"


def test_restricted_goods_sold_without_a_check_are_flagged_and_listed(signup, app, member):
    owner, till, _ = setup(signup, app, "pharmacy")
    drug = product(owner, "Codeine", "300", type="service")
    owner.put(f"{API}/pharmacy/restrictions/{drug['id']}", json={"min_age": 18, "prescription_required": True})
    assert till.get(f"{API}/pos/bootstrap").json()["restrictions"] == [
        {"product_id": drug["id"], "min_age": 18, "prescription_required": True}]
    cashier = member(owner, "c@a.com")
    unchecked = submit(till, sale(till, cashier, drug)).json()
    assert unchecked["flags"] == ["restricted_unchecked"]
    self_checked = sale(till, cashier, drug, checks=[{"line": 0, "reference": "RX1",
                                                      "confirmed_by": cashier.user["id"]}])
    assert submit(till, self_checked).json()["flags"] == ["restricted_unchecked"]
    good = sale(till, cashier, drug, checks=[{"line": 0, "reference": "RX2", "confirmed_by": owner.user["id"]}])
    assert submit(till, good).json()["flags"] == []
    rows = get(owner, "/pharmacy/register", start=str(TODAY - timedelta(days=1)), end=str(TODAY + timedelta(days=1)))
    assert sorted((r["reference"], r["confirmed_by"]) for r in rows) == [
        ("", ""), ("RX1", "c"), ("RX2", "Olive Owner")]
    assert cashier.get(f"{API}/pharmacy/register", params={"start": str(TODAY), "end": str(TODAY)}).status_code == 403


def wholesale(signup, app):
    owner, till, branch = setup(signup, app, "wholesale")
    crate = product(owner, "Crate", "500", sku="CR1", type="service")
    buyer = post(owner, "/customers", {"name": "Duka Ltd", "phone": "0700000009", "price_group": "trade",
                                       "credit_limit": "100000"}, 201)
    post(owner, "/price-lists", {"name": "Trade", "customer_group": "trade"}, 201)
    [listed] = owner.get(f"{API}/price-lists").json()
    owner.put(f"{API}/price-lists/{listed['id']}/prices",
              json=[{"product_id": crate["id"], "price": "400", "min_quantity": "10"}])
    return owner, till, branch, crate, buyer


def test_an_order_is_delivered_in_parts_with_a_minimum_and_trade_prices(signup, app):
    owner, till, branch, crate, buyer = wholesale(signup, app)
    owner.put(f"{API}/wholesale/minimums", json={"product_id": crate["id"], "customer_group": "trade",
                                                 "min_quantity": "10"})
    order = {"branch_id": branch, "customer_id": buyer["id"], "lines": [{"product_id": crate["id"], "quantity": "5"}]}
    assert "at least 10" in post(owner, "/wholesale/orders", order, 422)["error"]["message"]
    order["lines"][0]["quantity"] = "20"
    made = post(owner, "/wholesale/orders", order, 201)
    assert made["total"] == "8000.00" and made["status"] == "open"
    path = f"/wholesale/orders/{made['id']}"
    line = made["lines"][0]["id"]
    first = post(owner, f"{path}/deliver", {"lines": [{"id": line, "quantity": "12"}]})
    assert first["status"] == "part_delivered" and first["lines"][0]["backorder"] == "8"
    [note] = first["deliveries"]
    assert note["number"] == "DN-00001" and note["bill"]["total"] == "4800.00" and "12 x Crate" in note["text"]
    post(owner, f"{path}/deliver", {"lines": [{"id": line, "quantity": "9"}]}, 422)
    second = post(owner, f"{path}/deliver", {"lines": [{"id": line, "quantity": "8"}]})
    assert second["status"] == "delivered" and len(till.get(f"{API}/pos/documents").json()) == 2


def test_orders_can_be_imported_and_statements_show_what_is_due(signup, app):
    owner, till, branch, crate, buyer = wholesale(signup, app)
    checked = post(owner, "/wholesale/orders/import", {"branch_id": branch, "customer_id": buyer["id"],
                                                       "csv": "sku,quantity\nCR1,3\nNOPE,1\n"})
    assert checked["errors"] == ["Line 3: no product with SKU NOPE"] and checked["order"] is None
    made = post(owner, "/wholesale/orders/import", {"branch_id": branch, "customer_id": buyer["id"],
                                                    "csv": "sku,quantity\nCR1,3\n"})["order"]
    assert made["total"] == "1500.00"

    owner.put(f"{API}/wholesale/terms/{buyer['id']}", json={"terms_days": 30})
    body = sale(till, owner, crate, customer={"id": buyer["id"]}, approved_by=owner.user["id"],
                payments=[pay(amount="100.00")])
    body["tendered"] = "100.00"
    assert submit(till, body).json()["flags"] == []
    statement = get(owner, f"/wholesale/statements/{buyer['id']}")
    [row] = statement["rows"]
    assert (row["total"], row["balance"], row["due"]) == ("500.00", "400.00", str(TODAY + timedelta(days=30)))
    assert statement["balance"] == "400.00" and statement["overdue"] == "0.00" and "400.00" in statement["text"]
