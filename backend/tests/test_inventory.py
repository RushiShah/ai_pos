from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, submit


def shop(signup, app, **extra):
    owner = signup()
    item = product(owner, name="Milk", **extra)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    main = owner.get(f"{API}/warehouses").json()[0]["id"]
    back = owner.post(f"{API}/warehouses", json={"branch_id": branch, "name": "Back store"}).json()["id"]
    return owner, item, main, back


def move(owner, item, warehouse, quantity, kind="receive", **extra):
    r = owner.post(f"{API}/stock/movements", json={"product_id": item["id"], "warehouse_id": warehouse,
                                                   "kind": kind, "quantity": quantity, "reason": "test", **extra})
    assert r.status_code == 201, r.text


def level(owner, item, warehouse):
    rows = owner.get(f"{API}/stock/levels?warehouse_id={warehouse}").json()
    return next((r for r in rows if r["product_id"] == item["id"]), None)


def test_a_transfer_is_in_transit_until_it_is_received_and_shortfalls_show(signup, app):
    owner, item, main, back = shop(signup, app)
    move(owner, item, main, "10")
    t = owner.post(f"{API}/stock/transfers", json={"from_warehouse_id": main, "to_warehouse_id": back,
                                                   "lines": [{"product_id": item["id"], "quantity": "6"}]})
    assert t.status_code == 201, t.text
    url = f"{API}/stock/transfers/{t.json()['id']}"
    assert level(owner, item, main)["on_hand"] == "10"
    assert owner.post(f"{url}/receive", json={"lines": []}).status_code == 409
    assert owner.post(f"{url}/dispatch", json={}).status_code == 200
    assert owner.post(f"{url}/dispatch", json={}).status_code == 409
    assert level(owner, item, main)["on_hand"] == "4" and level(owner, item, back)["incoming"] == "6"
    r = owner.post(f"{url}/receive", json={"lines": [{"product_id": item["id"], "quantity": "7"}]})
    assert r.status_code == 422
    r = owner.post(f"{url}/receive", json={"lines": [{"product_id": item["id"], "quantity": "5"}]})
    assert r.status_code == 200, r.text
    assert level(owner, item, back)["on_hand"] == "5" and level(owner, item, back)["incoming"] == "0"
    line = owner.get(f"{API}/stock/transfers").json()[0]["lines"][0]
    assert (line["quantity"], line["received"]) == ("6", "5")


def test_more_than_is_there_cannot_be_dispatched(signup, app):
    owner, item, main, back = shop(signup, app)
    move(owner, item, main, "2")
    t = owner.post(f"{API}/stock/transfers", json={"from_warehouse_id": main, "to_warehouse_id": back,
                                                   "lines": [{"product_id": item["id"], "quantity": "3"}]}).json()
    r = owner.post(f"{API}/stock/transfers/{t['id']}/dispatch", json={})
    assert r.status_code == 409 and level(owner, item, main)["on_hand"] == "2"


def test_a_blind_count_posts_the_variance_it_found_when_it_was_submitted(signup, app, member):
    owner, item, main, _ = shop(signup, app)
    move(owner, item, main, "10")
    c = owner.post(f"{API}/stock/counts", json={"warehouse_id": main}).json()
    assert c["lines"][0]["expected"] is None
    url = f"{API}/stock/counts/{c['id']}"
    assert owner.post(f"{url}/post", json={}).status_code == 409
    r = owner.post(f"{url}/submit", json={"lines": [{"product_id": item["id"], "counted": "8"}]})
    assert r.status_code == 200, r.text
    assert (r.json()["lines"][0]["expected"], r.json()["lines"][0]["variance"]) == ("10", "-2")
    move(owner, item, main, "5")  # arrives between counting and approval
    clerk = member(owner, "w@a.com", role="Warehouse Operator")
    assert clerk.post(f"{url}/post", json={}).status_code == 403
    assert owner.post(f"{url}/post", json={}).status_code == 200
    assert owner.post(f"{url}/post", json={}).status_code == 409
    assert level(owner, item, main)["on_hand"] == "13"


def test_reorder_suggestions_count_what_is_reserved_and_coming(signup, app):
    owner, item, main, back = shop(signup, app)
    move(owner, item, main, "10")
    r = owner.put(f"{API}/stock/reorder", json={"product_id": item["id"], "warehouse_id": main,
                                                "reorder_point": "5", "reorder_quantity": "20", "safety_stock": "2",
                                                "bin": "A-3"})
    assert r.status_code == 200, r.text
    assert owner.get(f"{API}/stock/suggestions").json() == []
    till = enrol(owner, app)
    owner.put(f"{API}/settings/sales.orders_enabled", json={"value": True})
    order = till.post(f"{API}/pos/documents", json={
        "kind": "order", "cashier_id": owner.user["id"], "total": "700.00",
        "lines": [{"product_id": item["id"], "name": "Milk", "quantity": "7", "unit_price": "100"}]})
    assert order.status_code == 201, order.text
    lvl = level(owner, item, main)
    assert (lvl["on_hand"], lvl["reserved"], lvl["available"], lvl["bin"]) == ("10", "7", "3", "A-3")
    s = owner.get(f"{API}/stock/suggestions").json()[0]
    assert (s["name"], s["suggested"]) == ("Milk", "20")


def test_batches_leave_first_expiry_first_and_expired_ones_stay(signup, app):
    owner, item, main, _ = shop(signup, app, tracking="batch")
    move(owner, item, main, "5", batch="LATE", expiry="2099-06-01", unit_cost="10")
    move(owner, item, main, "5", batch="SOON", expiry="2099-01-01", unit_cost="20")
    move(owner, item, main, "5", batch="OLD", expiry="2020-01-01", unit_cost="10")
    move(owner, item, main, "7", kind="damage")
    batches = {b["code"]: b["on_hand"] for b in owner.get(f"{API}/stock/batches").json()}
    assert batches == {"OLD": "5", "LATE": "3"}
    expiring = owner.get(f"{API}/stock/batches?expiring_days=30").json()
    assert [(b["code"], b["expired"]) for b in expiring] == [("OLD", True)]


def test_a_batch_can_be_traced_to_who_received_it(signup, app):
    owner, item, main, _ = shop(signup, app, tracking="batch")
    move(owner, item, main, "5", batch="B1", expiry="2099-01-01")
    till = enrol(owner, app)
    body = sale(till, owner, item, quantity="2", customer={"id": str(new_id()), "name": "Asha", "phone": "0700"})
    assert submit(till, body).json()["flags"] == []
    batch = owner.get(f"{API}/stock/batches").json()[0]
    assert batch["on_hand"] == "3"
    trace = owner.get(f"{API}/stock/batches/{batch['id']}/trace").json()
    assert trace["sales"] == [{"number": body["number"], "quantity": "2", "customer": "Asha", "phone": "0700",
                               "sold_at": trace["sales"][0]["sold_at"]}]


def test_serial_numbers_go_in_one_by_one_and_leave_as_named(signup, app):
    owner, item, main, _ = shop(signup, app, tracking="serial")
    bad = owner.post(f"{API}/stock/movements", json={"product_id": item["id"], "warehouse_id": main,
                                                     "kind": "receive", "quantity": "2", "reason": "x",
                                                     "serials": ["S1"]})
    assert bad.status_code == 422
    move(owner, item, main, "2", serials=["S1", "S2"])
    till = enrol(owner, app)
    body = sale(till, owner, item)
    body["lines"][0]["serials"] = ["S2"]
    assert submit(till, body).json()["flags"] == []
    assert [b["code"] for b in owner.get(f"{API}/stock/batches").json()] == ["S1"]
    unknown = sale(till, owner, item)
    unknown["lines"][0]["serials"] = ["NOPE"]
    assert "serial_unknown" in submit(till, unknown).json()["flags"]


def test_cost_is_a_weighted_average_and_stock_can_be_valued_both_ways(signup, app):
    owner, item, main, _ = shop(signup, app)
    move(owner, item, main, "10", unit_cost="10")
    move(owner, item, main, "10", unit_cost="20")
    assert owner.get(f"{API}/products/{item['id']}").json()["cost"].startswith("15")
    move(owner, item, main, "5", kind="damage")
    rows = owner.get(f"{API}/stock/valuation").json()
    assert (rows["method"], rows["total"], rows["rows"][0]["quantity"]) == ("average", "225.00", "15")
    owner.put(f"{API}/settings/inventory.costing_method", json={"value": "fifo"})
    assert owner.get(f"{API}/stock/valuation").json()["total"] == "250.00"


def test_another_business_sees_none_of_it(signup, app):
    owner, item, main, back = shop(signup, app)
    t = owner.post(f"{API}/stock/transfers", json={"from_warehouse_id": main, "to_warehouse_id": back,
                                                   "lines": [{"product_id": item["id"], "quantity": "1"}]}).json()
    other = signup("b@b.com", business_name="Other")
    assert other.get(f"{API}/stock/transfers").json() == []
    assert other.post(f"{API}/stock/transfers/{t['id']}/dispatch", json={}).status_code == 404
