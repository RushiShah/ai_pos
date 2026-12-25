from tests.pos_helpers import API, product
from tests.test_inventory import level


def shop(signup):
    owner = signup()
    item = product(owner, name="Rice", price="100")
    warehouse = owner.get(f"{API}/warehouses").json()[0]["id"]
    r = owner.post(f"{API}/suppliers", json={"name": "Grain Co", "terms_days": 30, "email": "a@grain.co"})
    assert r.status_code == 201, r.text
    return owner, item, warehouse, r.json()["id"]


def order(owner, item, warehouse, supplier, quantity="10", cost="50"):
    r = owner.post(f"{API}/purchase-orders", json={"supplier_id": supplier, "warehouse_id": warehouse, "lines": [
        {"product_id": item["id"], "quantity": quantity, "unit_cost": cost}]})
    assert r.status_code == 201, r.text
    return r.json()


def receive(owner, item, warehouse, supplier, quantity, order_id=None, cost="50", **extra):
    return owner.post(f"{API}/goods-receipts", json={
        "supplier_id": supplier, "warehouse_id": warehouse, "order_id": order_id,
        "lines": [{"product_id": item["id"], "quantity": quantity, "unit_cost": cost, **extra}]})


def invoice(owner, item, supplier, quantity, cost="50", order_id=None, number="INV-9", **extra):
    total = str(int(quantity) * int(cost))
    return owner.post(f"{API}/supplier-invoices", json={
        "supplier_id": supplier, "order_id": order_id, "number": number, "invoice_date": "2026-01-01",
        "lines": [{"product_id": item["id"], "quantity": quantity, "unit_cost": cost}], "total": total, **extra})


def supplier_view(owner, supplier):
    return owner.get(f"{API}/suppliers/{supplier}").json()


def test_an_order_is_approved_received_in_parts_and_shows_as_incoming(signup, member):
    owner, item, warehouse, supplier = shop(signup)
    po = order(owner, item, warehouse, supplier)
    assert po["status"] == "requested" and po["number"] == "PO-000001" and po["total"] == "500.00"
    assert receive(owner, item, warehouse, supplier, "1", po["id"]).status_code == 409
    clerk = member(owner, "w@a.com", role="Warehouse Operator")
    assert clerk.post(f"{API}/purchase-orders/{po['id']}/approve", json={}).status_code in (403, 404)
    assert owner.post(f"{API}/purchase-orders/{po['id']}/approve", json={}).status_code == 200
    assert level(owner, item, warehouse) is None or level(owner, item, warehouse)["incoming"] == "10"
    r = receive(owner, item, warehouse, supplier, "4", po["id"])
    assert r.status_code == 201, r.text
    assert r.json()["number"] == "GRN-000001"
    assert level(owner, item, warehouse)["on_hand"] == "4" and level(owner, item, warehouse)["incoming"] == "6"
    assert receive(owner, item, warehouse, supplier, "7", po["id"]).status_code == 422
    assert receive(owner, item, warehouse, supplier, "6", po["id"]).status_code == 201
    assert owner.get(f"{API}/purchase-orders").json()[0]["status"] == "received"
    assert owner.get(f"{API}/products/{item['id']}").json()["cost"].startswith("50")


def test_an_invoice_is_matched_against_the_order_and_what_arrived(signup):
    owner, item, warehouse, supplier = shop(signup)
    po = order(owner, item, warehouse, supplier)
    owner.post(f"{API}/purchase-orders/{po['id']}/approve", json={})
    receive(owner, item, warehouse, supplier, "4", po["id"])
    bad = invoice(owner, item, supplier, "10", order_id=po["id"], number="A").json()
    assert bad["status"] == "mismatch" and "only 4 received" in bad["differences"][0]
    assert supplier_view(owner, supplier)["balance"] == "0.00"  # nothing is owed on a disputed invoice
    good = invoice(owner, item, supplier, "4", order_id=po["id"], number="B")
    assert good.status_code == 201 and good.json()["status"] == "matched", good.text
    assert good.json()["due_date"] == "2026-01-31"
    assert invoice(owner, item, supplier, "4", order_id=po["id"], number="B").status_code == 409
    view = supplier_view(owner, supplier)
    assert (view["balance"], view["overdue"]) == ("200.00", "200.00")
    assert owner.post(f"{API}/supplier-invoices/{bad['id']}/approve", json={}).status_code == 200
    assert supplier_view(owner, supplier)["balance"] == "700.00"


def test_payments_and_returns_reduce_what_is_owed(signup):
    owner, item, warehouse, supplier = shop(signup)
    receive(owner, item, warehouse, supplier, "10")
    i = invoice(owner, item, supplier, "10").json()
    assert i["status"] == "unmatched"
    owner.post(f"{API}/supplier-invoices/{i['id']}/approve", json={})
    r = owner.post(f"{API}/supplier-payments", json={"supplier_id": supplier, "amount": "300", "method": "bank",
                                                     "paid_on": "2026-02-01", "reference": "TX1"})
    assert r.status_code == 201, r.text
    r = owner.post(f"{API}/purchase-returns", json={"supplier_id": supplier, "warehouse_id": warehouse,
                                                    "reason": "Damp", "lines": [
                                                        {"product_id": item["id"], "quantity": "2", "unit_cost": "50"}]})
    assert r.status_code == 201, r.text
    assert r.json()["number"] == "DN-000001" and level(owner, item, warehouse)["on_hand"] == "8"
    view = supplier_view(owner, supplier)
    assert view["balance"] == "100.00"
    assert [e["kind"] for e in view["statement"]] == ["invoice", "payment", "return"]
    too_many = owner.post(f"{API}/purchase-returns", json={"supplier_id": supplier, "warehouse_id": warehouse,
                                                           "reason": "x", "lines": [{"product_id": item["id"],
                                                                                     "quantity": "99",
                                                                                     "unit_cost": "50"}]})
    assert too_many.status_code == 409


def test_supplier_prices_fill_orders_and_suggestions_become_one(signup):
    owner, item, warehouse, supplier = shop(signup)
    r = owner.put(f"{API}/suppliers/{supplier}/products", json={"product_id": item["id"], "sku": "R-1",
                                                                "price": "45", "lead_days": 7})
    assert r.status_code == 200, r.text
    owner.put(f"{API}/stock/reorder", json={"product_id": item["id"], "warehouse_id": warehouse,
                                            "reorder_point": "5", "reorder_quantity": "20"})
    r = owner.post(f"{API}/purchase-orders/from-suggestions", json={"supplier_id": supplier, "warehouse_id": warehouse})
    assert r.status_code == 201, r.text
    po = r.json()
    assert po["lines"][0]["quantity"] == "20" and po["total"] == "900.00" and po["expected_on"]
    owner.post(f"{API}/purchase-orders/{po['id']}/approve", json={})
    receive(owner, item, warehouse, supplier, "20", po["id"], cost="45")
    view = supplier_view(owner, supplier)
    perf = view["performance"]
    assert (perf["orders"], perf["on_time_percent"], perf["fill_percent"], perf["lead_days"]) == (1, 100, 100, 0)
    assert view["prices"][0]["unit_cost"] == "45.00"


def test_another_business_cannot_see_suppliers_or_orders(signup):
    owner, item, warehouse, supplier = shop(signup)
    po = order(owner, item, warehouse, supplier)
    other = signup("b@b.com", business_name="Other")
    assert other.get(f"{API}/suppliers").json() == []
    assert other.get(f"{API}/suppliers/{supplier}").status_code == 404
    assert other.post(f"{API}/purchase-orders/{po['id']}/approve", json={}).status_code == 404
