from datetime import datetime, timezone

from app.core.ids import new_id
from tests.pos_helpers import API, enrol, pay, product, sale, submit


def now():
    return datetime.now(timezone.utc).isoformat()


def shop(signup, app):
    owner = signup()
    item = product(owner, track_stock=False)
    return owner, item, enrol(owner, app)


def open_shift(till, who, float_="500", **extra):
    body = {"id": str(new_id()), "cashier_id": who.user["id"], "opened_at": now(), "opening_float": float_, **extra}
    r = till.post(f"{API}/pos/shifts", json=body)
    assert r.status_code == 200, r.text
    return body["id"]


def move(till, who, shift, kind, amount="0", reason="why", id=None):
    return till.post(f"{API}/pos/cash", json={"id": id or str(new_id()), "shift_id": shift, "kind": kind,
                                              "cashier_id": who.user["id"], "at": now(), "amount": amount,
                                              "reason": reason})


def close(till, who, shift, counted, note=""):
    return till.post(f"{API}/pos/shifts/close", json={"shift_id": shift, "cashier_id": who.user["id"],
                                                      "closed_at": now(), "counted": counted, "note": note})


def report(owner, shift):
    return owner.get(f"{API}/shifts/{shift}").json()


def test_expected_cash_is_float_plus_cash_taken_plus_in_minus_out(signup, app):
    owner, item, till = shop(signup, app)
    shift = open_shift(till, owner)
    body = sale(till, owner, item, quantity="3", tendered="200", shift_id=shift,
                payments=[pay("cash", "120"), pay("card", "180")])
    body["tendered"] = "120"
    assert submit(till, body).json()["flags"] == []
    for kind, amount in [("in", "50"), ("paid_in", "20"), ("out", "30"), ("paid_out", "15"), ("drawer", "0")]:
        assert move(till, owner, shift, kind, amount).status_code == 200
    r = close(till, owner, shift, "640", "short by five")
    assert r.status_code == 200, r.text
    z = report(owner, shift)
    assert (z["expected"], z["counted"], z["difference"]) == ("645.00", "640.00", "-5.00")
    assert {p["method"]: p["amount"] for p in z["payments"]} == {"cash": "120.00", "card": "180.00"}
    assert z["sales"] == {"count": 1, "total": "300.00"} and z["by_cashier"][0]["count"] == 1
    assert z["drawer_opens"] == 1 and z["changed"] is False


def test_resends_are_recorded_once(signup, app):
    owner, _, till = shop(signup, app)
    shift = open_shift(till, owner)
    open_shift(till, owner, id=shift)
    movement = str(new_id())
    move(till, owner, shift, "in", "10", id=movement)
    move(till, owner, shift, "in", "10", id=movement)
    assert close(till, owner, shift, "510").status_code == 200
    assert close(till, owner, shift, "510").status_code == 200
    assert close(till, owner, shift, "999").status_code == 409
    assert report(owner, shift)["expected"] == "510.00"


def test_a_sale_arriving_after_closing_marks_the_report_changed(signup, app):
    owner, item, till = shop(signup, app)
    shift = open_shift(till, owner)
    late = sale(till, owner, item, shift_id=shift)
    close(till, owner, shift, "600")
    submit(till, late)
    z = report(owner, shift)
    assert (z["expected_at_close"], z["expected"], z["changed"]) == ("500.00", "600.00", True)


def test_a_cashier_counting_blind_is_not_told_what_to_expect(signup, app):
    owner, _, till = shop(signup, app)
    shift = open_shift(till, owner)
    x = till.get(f"{API}/pos/shifts/{shift}").json()
    assert x["expected"] is None and x["payments"] == []
    close(till, owner, shift, "500")
    assert till.get(f"{API}/pos/shifts/{shift}").json()["expected"] == "500.00"
    owner.put(f"{API}/settings/pos.blind_count", json={"value": False})
    other = open_shift(till, owner)
    assert till.get(f"{API}/pos/shifts/{other}").json()["expected"] == "500.00"


def test_the_till_learns_its_open_shift_and_the_rules(signup, app):
    owner, _, till = shop(signup, app)
    data = till.get(f"{API}/pos/bootstrap").json()
    assert (data["shift"], data["require_shift"], data["blind_count"]) == (None, True, True)
    shift = open_shift(till, owner)
    assert till.get(f"{API}/pos/bootstrap").json()["shift"]["id"] == shift
    close(till, owner, shift, "500")
    assert till.get(f"{API}/pos/bootstrap").json()["shift"] is None


def test_sales_without_a_known_shift_are_flagged_once_the_register_uses_shifts(signup, app):
    owner, item, till = shop(signup, app)
    assert submit(till, sale(till, owner, item)).json()["flags"] == []
    open_shift(till, owner)
    assert submit(till, sale(till, owner, item)).json()["flags"] == ["no_shift"]
    assert submit(till, sale(till, owner, item, shift_id=str(new_id()))).json()["flags"] == ["unknown_shift"]
    owner.put(f"{API}/settings/pos.require_shift", json={"value": False})
    assert submit(till, sale(till, owner, item)).json()["flags"] == []


def test_money_taken_outside_a_sale_joins_the_open_shift(signup, app):
    owner, _, till = shop(signup, app)
    owner.put(f"{API}/settings/payments.methods", json={"value": ["cash", "gift_card"]})
    shift = open_shift(till, owner)
    r = till.post(f"{API}/pos/gift-cards", json={**pay("cash", "300"), "cashier_id": owner.user["id"]})
    assert r.status_code == 200, r.text
    assert report(owner, shift)["expected"] == "800.00"


def test_a_difference_is_signed_off_only_with_an_explanation(signup, app):
    owner, _, till = shop(signup, app)
    shift = open_shift(till, owner)
    assert owner.post(f"{API}/shifts/{shift}/approve", json={}).status_code == 409  # still open
    close(till, owner, shift, "490")
    assert owner.post(f"{API}/shifts/{shift}/approve", json={}).status_code == 422
    r = owner.post(f"{API}/shifts/{shift}/approve", json={"note": "Coins miscounted"})
    assert r.status_code == 200, r.text
    z = report(owner, shift)
    assert z["approved_by"] == owner.user["name"] and z["note"] == "Coins miscounted"
    assert owner.post(f"{API}/shifts/{shift}/approve", json={}).status_code == 409


def test_a_manager_can_close_a_shift_left_open_and_a_cashier_cannot_sign_off(signup, app, member):
    owner, _, till = shop(signup, app)
    shift = open_shift(till, owner)
    cashier = member(owner, "c@a.com", role="Cashier")
    assert cashier.post(f"{API}/shifts/{shift}/close", json={"counted": "500"}).status_code == 403
    assert owner.post(f"{API}/shifts/{shift}/close", json={"counted": "500"}).status_code == 200
    assert cashier.post(f"{API}/shifts/{shift}/approve", json={}).status_code == 403
    assert [s["id"] for s in owner.get(f"{API}/shifts").json()] == [shift]


def test_another_business_cannot_see_or_close_a_shift(signup, app):
    owner, _, till = shop(signup, app)
    shift = open_shift(till, owner)
    other = signup("b@b.com", business_name="Other")
    other_till = enrol(other, app)
    assert other.get(f"{API}/shifts/{shift}").status_code == 404
    assert close(other_till, other, shift, "0").status_code == 404


def test_blind_counting_cannot_be_got_around(signup, app, member):
    owner, item, till = shop(signup, app)
    shift = open_shift(till, owner)
    submit(till, sale(till, owner, item, shift_id=shift))
    x = till.get(f"{API}/pos/shifts/{shift}").json()
    assert x["sales"] == {"count": 1, "total": None} and x["by_cashier"] == []
    cashier = member(owner, "c@a.com", role="Cashier")
    assert cashier.get(f"{API}/shifts/{shift}").json()["expected"] is None
    assert cashier.get(f"{API}/shifts").json()[0]["expected"] is None
    assert owner.get(f"{API}/shifts/{shift}").json()["expected"] == "600.00"  # who signs off may look
