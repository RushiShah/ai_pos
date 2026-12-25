from tests.pos_helpers import API, enrol, sale, set_till_pin, submit
from tests.test_purchasing import receive, shop
from tests.test_services import get, post


def put(c, path, body):
    r = c.put(f"{API}{path}", json=body)
    assert r.status_code == 200, r.text


def test_consigned_goods_are_owed_for_only_once_sold(signup, app):
    owner, item, warehouse, supplier = shop(signup)
    set_till_pin(owner)
    till = enrol(owner, app)
    put(owner, f"/suppliers/{supplier}/products", {"product_id": item["id"], "price": "40"})
    put(owner, f"/consignment/products/{item['id']}", {"supplier_id": supplier})
    assert receive(owner, item, warehouse, supplier, "10", cost="40").status_code == 201
    assert get(owner, "/stock/valuation")["total"] == "0.00"  # still the supplier's
    assert get(owner, "/consignment/statement", supplier_id=supplier)["total"] == "0.00"
    assert submit(till, sale(till, owner, item, quantity="3")).status_code == 200
    due = get(owner, "/consignment/statement", supplier_id=supplier)
    assert (due["lines"][0]["quantity"], due["total"]) == ("3", "120.00")
    invoice = post(owner, "/consignment/settle", {"supplier_id": supplier}, 201)
    assert invoice["number"] == "CONS-000001" and invoice["total"] == "120.00"
    assert get(owner, f"/suppliers/{supplier}")["balance"] == "120.00"
    post(owner, "/consignment/settle", {"supplier_id": supplier}, 422)  # nothing new to settle


def test_serial_items_can_be_costed_one_by_one(signup, app):
    owner, _, warehouse, supplier = shop(signup)
    set_till_pin(owner)
    till = enrol(owner, app)
    put(owner, "/settings/inventory.costing_method", {"value": "specific"})
    r = owner.post(f"{API}/products", json={"name": "Laptop", "price": "1000", "tracking": "serial"})
    laptop = r.json()
    receive(owner, laptop, warehouse, supplier, "1", cost="600", serials=["A1"])
    receive(owner, laptop, warehouse, supplier, "1", cost="800", serials=["B2"])
    body = sale(till, owner, laptop)
    body["lines"][0]["serials"] = ["A1"]
    assert submit(till, body).status_code == 200
    value = get(owner, "/stock/valuation")
    assert value["method"] == "specific" and value["total"] == "800.00"
    [row] = get(owner, "/reports/margin", start="2026-01-01", end="2027-12-31")["rows"]
    assert row["cost"] == "600.00" and row["profit"] == "400.00"
