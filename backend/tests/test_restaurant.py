from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit


def post(c, path, body=None, status=200):
    r = c.post(f"{API}{path}", json=body or {})
    assert r.status_code == status, r.text
    return r.json()


def get(c, path, **params):
    r = c.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def setup(signup, app):
    owner = signup()
    set_till_pin(owner)
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    till = enrol(owner, app)
    post(owner, "/modules/restaurant/activate")
    return owner, till, branch


def table(owner, branch, name="T1"):
    return post(owner, "/restaurant/tables", {"branch_id": branch, "name": name, "seats": 4}, 201)["id"]


def open_ticket(c, branch, table_id=None, order_type="dine_in"):
    return post(c, "/restaurant/tickets", {"id": str(new_id()), "branch_id": branch, "order_type": order_type,
                                           "table_id": table_id, "guests": 2}, 201)


def add(c, ticket, item, quantity="1", modifiers=()):
    return post(c, f"/restaurant/tickets/{ticket['id']}/items", {"items": [
        {"id": str(new_id()), "product_id": item["id"], "quantity": quantity, "modifiers": list(modifiers)}]})


def test_the_module_must_be_switched_on(signup):
    owner = signup()
    r = owner.get(f"{API}/restaurant/tables")
    assert r.status_code == 403 and r.json()["error"]["code"] == "module_inactive"


def test_a_table_is_served_and_the_bill_is_paid_at_the_till(signup, app):
    owner, till, branch = setup(signup, app)
    burger = product(owner, "Burger", "500", type="service")
    cheese = product(owner, "Extra cheese", "50", type="service")
    post(owner, "/restaurant/modifier-groups", {"name": "Add-ons", "min_select": 0, "max_select": 2,
                                                "option_ids": [cheese["id"]], "product_ids": [burger["id"]]}, 201)
    kitchen = post(owner, "/restaurant/stations", {"branch_id": branch, "name": "Grill"}, 201)
    where = table(owner, branch)
    ticket = add(owner, open_ticket(owner, branch, where), burger, "2", [cheese["id"]])
    assert ticket["total"] == "1100.00" and ticket["items"][0]["status"] == "new"
    assert get(owner, "/restaurant/kitchen", branch_id=branch) == []

    post(owner, f"/restaurant/tickets/{ticket['id']}/send")
    [line] = get(owner, "/restaurant/kitchen", branch_id=branch, station_id=kitchen["id"])
    assert line["name"] == "Burger" and line["modifiers"] == ["Extra cheese"] and line["table"] == "T1"
    post(owner, f"/restaurant/kitchen/{line['id']}", {"status": "ready"})
    post(owner, f"/restaurant/kitchen/{line['id']}", {"status": "preparing"}, 409)  # never backwards

    bill = post(owner, f"/restaurant/tickets/{ticket['id']}/bill")
    assert bill["total"] == "1100.00"
    assert get(owner, "/restaurant/floor", branch_id=branch)[0]["ticket"] is None  # free again
    [waiting] = [d for d in till.get(f"{API}/pos/documents").json() if d["id"] == bill["document_id"]]
    assert {(x["name"], x["quantity"], x["unit_price"]) for x in waiting["lines"]} == {
        ("Burger", "2", "500.0000"), ("Extra cheese", "2", "50.0000")}

    body = sale(till, owner, burger, quantity="2", document_id=bill["document_id"])
    extra = sale(till, owner, cheese, quantity="2")
    body["lines"] += extra["lines"]
    body["totals"] = {"net": "1100.00", "taxes": {}, "total": "1100.00", "payable": "1100.00"}
    body["tendered"] = "1100.00"
    r = submit(till, body)
    assert r.status_code == 200 and r.json()["flags"] == []
    assert get(owner, f"/restaurant/tickets/{ticket['id']}")["status"] == "paid"


def test_modifier_rules_are_enforced(signup, app):
    owner, _, branch = setup(signup, app)
    steak, rare, well = product(owner, "Steak"), product(owner, "Rare", "0"), product(owner, "Well done", "0")
    post(owner, "/restaurant/modifier-groups", {"name": "Cooked", "min_select": 1, "max_select": 1,
                                                "option_ids": [rare["id"], well["id"]],
                                                "product_ids": [steak["id"]]}, 201)
    ticket = open_ticket(owner, branch, order_type="takeaway")
    for chosen in ([], [rare["id"], well["id"]], [steak["id"]]):
        post(owner, f"/restaurant/tickets/{ticket['id']}/items",
             {"items": [{"id": str(new_id()), "product_id": steak["id"], "quantity": "1", "modifiers": chosen}]}, 422)
    add(owner, ticket, steak, modifiers=[rare["id"]])


def test_voids_comps_split_merge_and_move(signup, app, member):
    owner, _, branch = setup(signup, app)
    soup, bread = product(owner, "Soup", "200"), product(owner, "Bread", "100")
    one, two, three = (table(owner, branch, n) for n in ("T1", "T2", "T3"))
    waiter = member(owner, "w@a.com", role="Waiter")
    first = add(waiter, open_ticket(waiter, branch, one), soup, "3")
    open_again = waiter.post(f"{API}/restaurant/tickets", json={"id": str(new_id()), "branch_id": branch,
                                                                "order_type": "dine_in", "table_id": one})
    assert open_again.status_code == 409  # one open ticket per table
    second = add(waiter, open_ticket(waiter, branch, two), bread, "2")
    base = f"/restaurant/tickets/{first['id']}"
    post(waiter, f"{base}/send")
    soup_line = first["items"][0]["id"]
    post(waiter, f"{base}/items/{soup_line}/void", {"reason": "Spilt"}, 403)  # already in the kitchen
    post(waiter, f"{base}/items/{soup_line}/comp", {"reason": "Cold"}, 403)

    merged = post(waiter, f"{base}/merge", {"from_id": second["id"]})
    assert merged["total"] == "800.00" and len(merged["items"]) == 2
    assert get(owner, f"/restaurant/tickets/{second['id']}")["status"] == "cancelled"
    assert post(waiter, f"{base}/move", {"table_id": three})["table"] == "T3"

    split = post(waiter, f"{base}/items/{soup_line}/split", {"quantity": "1"})
    assert sorted(i["quantity"] for i in split["items"] if i["name"] == "Soup") == ["1", "2"]
    bread_line = next(i["id"] for i in split["items"] if i["name"] == "Bread")
    part = post(waiter, f"{base}/bill", {"items": [bread_line]})
    assert part["total"] == "200.00" and get(owner, base)["status"] == "open"
    post(owner, f"{base}/items/{soup_line}/comp", {"reason": "Cold"})
    rest = post(waiter, f"{base}/bill")
    assert rest["total"] == "200.00"  # one soup charged, two given
    assert get(owner, base)["status"] == "billed"
    post(owner, f"/documents/{rest['document_id']}/cancel")
    assert get(owner, base)["status"] == "open"  # a cancelled bill can be raised again


def test_service_charge_is_billed_for_dine_in_only(signup, app):
    owner, _, branch = setup(signup, app)
    owner.put(f"{API}/settings/restaurant.service_charge_percent", json={"value": 10})
    dish = product(owner, "Dish", "300")
    ticket = add(owner, open_ticket(owner, branch, table(owner, branch)), dish)
    assert post(owner, f"/restaurant/tickets/{ticket['id']}/bill")["total"] == "330.00"
    away = add(owner, open_ticket(owner, branch, order_type="takeaway"), dish)
    assert post(owner, f"/restaurant/tickets/{away['id']}/bill")["total"] == "300.00"


def test_reservations_do_not_overlap_and_delivery_orders_arrive(signup, app):
    owner, _, branch = setup(signup, app)
    where = table(owner, branch)
    body = {"branch_id": branch, "table_id": where, "name": "Asha", "phone": "0700", "covers": 2,
            "at": "2027-01-05T18:00:00Z", "minutes": 90}
    made = post(owner, "/restaurant/reservations", body, 201)
    post(owner, "/restaurant/reservations", {**body, "at": "2027-01-05T19:00:00Z"}, 409)
    post(owner, f"/restaurant/reservations/{made['id']}/status", {"status": "cancelled"})
    post(owner, "/restaurant/reservations", {**body, "at": "2027-01-05T19:00:00Z"}, 201)

    product(owner, "Wrap", "150")
    arrived = post(owner, "/restaurant/delivery/simulate", {"branch_id": branch}, 201)
    assert arrived["order_type"] == "delivery" and arrived["simulated"] and arrived["items"]


def test_menu_margin_uses_the_recipe(signup, app):
    owner, _, branch = setup(signup, app)
    flour = product(owner, "Flour", "10", cost="4", track_stock=True)
    product(owner, "Pizza", "100", type="kit", components=[{"product_id": flour["id"], "quantity": "5"}])
    rows = get(owner, "/reports/menu_margin", start="2026-01-01", end="2026-01-02")["rows"]
    assert rows == [{"name": "Pizza", "price": "100.00", "cost": "20.00", "margin": "80.00", "percent": "80"}]
