from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit
from tests.test_restaurant import add, get, open_ticket, post, table


def setup(signup, app):
    owner = signup()
    set_till_pin(owner)
    till = enrol(owner, app)
    register = owner.get(f"{API}/registers").json()[0]
    return owner, till, register


def device(owner, register, kind, **extra):
    return post(owner, "/hardware/devices", {"register_id": register["id"], "kind": kind, "name": kind, **extra}, 201)


def test_a_device_that_fails_shows_why_and_can_be_retried(signup, app):
    owner, till, register = setup(signup, app)
    printer = device(owner, register, "printer")
    assert printer["status"] == "not_tested"
    assert owner.patch(f"{API}/hardware/devices/{printer['id']}", json={"simulate": "paper_out"}).status_code == 200
    job = post(owner, f"/hardware/devices/{printer['id']}/test", status=201)
    assert job["status"] == "failed" and job["error"] == "Out of paper"
    [seen] = get(owner, "/hardware/devices", register_id=register["id"])
    assert seen["status"] == "error" and seen["last_error"] == "Out of paper"
    owner.patch(f"{API}/hardware/devices/{printer['id']}", json={"simulate": "ok"})
    again = post(owner, f"/hardware/jobs/{job['id']}/retry")
    assert again["status"] == "done" and again["attempts"] == 2 and again["error"] == ""
    assert get(owner, "/hardware/devices", register_id=register["id"])[0]["status"] == "ready"


def test_the_till_prints_a_receipt_at_the_chosen_width(signup, app):
    owner, till, register = setup(signup, app)
    device(owner, register, "printer")
    owner.put(f"{API}/settings/print.receipt_width", json={"value": 32})
    item = product(owner, "A product with a very long name indeed, far too long", track_stock=False)
    body = sale(till, owner, item)
    assert submit(till, body).status_code in (200, 201)
    assert [d["kind"] for d in get(till, "/pos/bootstrap")["hardware"]] == ["printer"]
    job = post(till, "/pos/hardware/receipt", {"sale_id": body["id"]}, 201)
    assert job["status"] == "done" and body["number"] in job["content"]
    assert max(len(row) for row in job["content"].splitlines()) <= 32
    assert job["content"].splitlines()[-1].strip()


def test_the_cash_drawer_opens_for_cash_and_only_an_approver_opens_it_otherwise(signup, app, member):
    owner, till, register = setup(signup, app)
    assert till.post(f"{API}/pos/hardware/drawer", json={"cashier_id": owner.user["id"],
                                                         "reason": "change"}).status_code == 404  # none set up
    device(owner, register, "cash_drawer")
    cashier = member(owner, "till@acme.com", "Cashier")
    refused = till.post(f"{API}/pos/hardware/drawer", json={"cashier_id": cashier.user["id"], "reason": "change"})
    assert refused.status_code == 403
    job = post(till, "/pos/hardware/drawer", {"cashier_id": cashier.user["id"], "approved_by": owner.user["id"],
                                              "reason": "change"}, 201)
    assert job["status"] == "done"
    body = sale(till, cashier, product(owner, track_stock=False))
    submit(till, body)
    post(till, "/pos/hardware/drawer", {"cashier_id": cashier.user["id"], "sale_id": body["id"]}, 201)
    log = owner.get(f"{API}/audit", params={"entity_type": "cash_drawer"}).json()
    assert [e["action"] for e in log["items"]] == ["drawer.open", "drawer.open"]


def test_kitchen_tickets_go_to_the_printer_of_their_station(signup, app):
    owner, till, register = setup(signup, app)
    branch = register["branch_id"]
    post(owner, "/modules/restaurant/activate")
    drinks = post(owner, "/categories", {"name": "Drinks"}, 201)
    bar = post(owner, "/restaurant/stations", {"branch_id": branch, "name": "Bar", "category_ids": [drinks["id"]]}, 201)
    grill = post(owner, "/restaurant/stations", {"branch_id": branch, "name": "Grill"}, 201)
    at_bar = device(owner, register, "kitchen_printer", station_id=bar["id"])
    at_grill = device(owner, register, "kitchen_printer", station_id=grill["id"])
    ticket = open_ticket(owner, branch, table(owner, branch))
    add(owner, ticket, product(owner, "Burger", "500", type="service"), "2")
    add(owner, ticket, product(owner, "Soda", "100", type="service", category_id=drinks["id"]))
    post(owner, f"/restaurant/tickets/{ticket['id']}/send")
    [on_bar] = get(owner, "/hardware/jobs", device_id=at_bar["id"])
    [on_grill] = get(owner, "/hardware/jobs", device_id=at_grill["id"])
    assert "Soda" in on_bar["content"] and "Burger" not in on_bar["content"]
    assert "2 x Burger" in on_grill["content"] and "T1" in on_grill["content"]
    post(owner, f"/restaurant/tickets/{ticket['id']}/send")  # nothing new to print
    assert len(get(owner, "/hardware/jobs", device_id=at_bar["id"])) == 1
