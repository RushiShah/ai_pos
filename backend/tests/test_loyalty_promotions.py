from app.core.ids import new_id
from tests.pos_helpers import API, enrol, methods, pay, product, sale, set_till_pin, submit


def setup(signup, app):
    owner = signup()
    set_till_pin(owner)
    return owner, enrol(owner, app)


def customer(owner, name="Ann", **extra):
    r = owner.post(f"{API}/customers", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def profile(owner, c):
    r = owner.get(f"{API}/customers/{c['id']}")
    assert r.status_code == 200, r.text
    return r.json()


def setting(owner, key, value):
    r = owner.put(f"{API}/settings/{key}", json={"value": value})
    assert r.status_code == 200, r.text


def offer(owner, **extra):
    r = owner.post(f"{API}/promotions", json={"name": "Ten off", "kind": "percent", "value": "10", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def sell(till, owner, item, who=None, quantity="1", **extra):
    if who:
        extra["customer"] = {"id": who["id"], "name": who["name"]}
    body = sale(till, owner, item, quantity=quantity, **extra)
    r = submit(till, body)
    assert r.status_code == 200, r.text
    return body, r.json()


def offered(till, owner, item, promo, amount="10.00", **extra):
    """A sale the way a till sends it: the offer is already in the line discount."""
    return sell(till, owner, item, discount=amount, promotions=[
        {"id": promo["id"], "line": 0, "name": promo["name"], "amount": amount}], **extra)


def test_profile_has_addresses_notes_and_history(signup, app):
    owner, till = setup(signup, app)
    ann = customer(owner, phone="0700", marketing_email=True, birthday="1990-05-04",
                   addresses=[{"label": "Home", "text": "1 Road"}])
    sell(till, owner, goods(owner), ann)
    assert owner.post(f"{API}/customers/{ann['id']}/notes",
                      json={"kind": "feedback", "text": "Liked it", "rating": 5}).status_code == 201
    got = profile(owner, ann)
    assert got["addresses"] == [{"label": "Home", "text": "1 Road"}] and got["marketing_email"]
    assert [n["text"] for n in got["notes"]] == ["Liked it"]
    assert got["spent"] == "100.00" and got["visits"] == 1 and got["owed"] == "0.00"
    assert got["sales"][0]["total"] == "100.00"


def test_points_are_earned_taken_back_on_return_and_redeemed_as_credit(signup, app):
    owner, till = setup(signup, app)
    setting(owner, "loyalty.enabled", True)
    setting(owner, "loyalty.earn_rate", "0.1")
    setting(owner, "loyalty.point_value", "2")
    ann = customer(owner)
    body, _ = sell(till, owner, goods(owner), ann, quantity="2")
    assert profile(owner, ann)["points"] == "20"
    r = till.post(f"{API}/pos/returns", json={
        "id": str(new_id()), "sale_id": body["id"], "cashier_id": owner.user["id"], "reason": "Broken",
        "lines": [{"line": 0, "quantity": "1"}], "refunds": [{"method": "cash", "amount": "100.00"}],
        "approval": {"approver_id": owner.user["id"], "pin": "482913"}})
    assert r.status_code == 200, r.text
    assert profile(owner, ann)["points"] == "10"
    redeem = {"id": str(new_id()), "points": "4"}
    for _ in range(2):  # a resend changes nothing
        r = owner.post(f"{API}/customers/{ann['id']}/redeem", json=redeem)
        assert r.status_code == 200, r.text
    got = profile(owner, ann)
    assert got["points"] == "6" and got["credit"] == "8.00"
    r = till.post(f"{API}/pos/customers/{ann['id']}/redeem",
                  json={"id": str(new_id()), "points": "7", "cashier_id": owner.user["id"]})
    assert r.status_code == 422, r.text


def test_a_tier_multiplies_earning_and_a_referral_rewards_both(signup, app):
    owner, till = setup(signup, app)
    setting(owner, "loyalty.enabled", True)
    setting(owner, "loyalty.referral_points", 50)
    setting(owner, "loyalty.tiers", [{"name": "Gold", "min_spend": "100", "multiplier": "2"}])
    bob = customer(owner, "Bob")
    ann = customer(owner, referred_by=bob["id"])
    item = goods(owner)
    sell(till, owner, item, ann)
    assert profile(owner, ann)["points"] == "150" and profile(owner, bob)["points"] == "50"
    assert profile(owner, ann)["tier"] == "Gold"
    sell(till, owner, item, ann)
    assert profile(owner, ann)["points"] == "350"  # 100 spent, doubled, and no second referral bonus


def test_duplicates_merge_without_rewriting_sales(signup, app):
    owner, till = setup(signup, app)
    setting(owner, "loyalty.enabled", True)
    methods(owner, "cash", "credit")
    keep = customer(owner, "Ann Lee", phone="0700 111", email="ann@x.com")
    dupe = customer(owner, "A. Lee", phone="0700111")
    sell(till, owner, goods(owner), dupe)
    till.post(f"{API}/pos/customers/{dupe['id']}/topup", json={**pay(amount="30.00"), "cashier_id": owner.user["id"]})
    groups = owner.get(f"{API}/customers/duplicates").json()
    assert [{c["id"] for c in g} for g in groups] == [{keep["id"], dupe["id"]}]
    r = owner.post(f"{API}/customers/{keep['id']}/merge", json={"from_id": dupe["id"]})
    assert r.status_code == 200, r.text
    got = profile(owner, keep)
    assert got["visits"] == 1 and got["points"] == "100" and got["credit"] == "30.00"
    assert [c["id"] for c in owner.get(f"{API}/customers").json()] == [keep["id"]]
    sell(till, owner, goods(owner, "Tea"), dupe)  # a till that has not synced yet
    assert profile(owner, keep)["visits"] == 2


def test_a_balance_beyond_the_credit_limit_is_flagged(signup, app):
    owner, till = setup(signup, app)
    ann = customer(owner, credit_limit="150")
    item = goods(owner)
    _, first = sell(till, owner, item, ann, tendered="0")
    assert first["flags"] == []
    _, second = sell(till, owner, item, ann, tendered="0")
    assert second["flags"] == ["credit_limit_exceeded"]
    assert till.get(f"{API}/pos/bootstrap").json()["customers"][0]["owed"] == "200.00"


def test_an_offer_reaches_the_till_and_is_checked_and_explained(signup, app):
    owner, till = setup(signup, app)
    promo = offer(owner)
    assert [p["name"] for p in till.get(f"{API}/pos/bootstrap").json()["promotions"]] == ["Ten off"]
    item = goods(owner)
    _, got = offered(till, owner, item, promo)
    assert got["flags"] == []
    assert owner.get(f"{API}/sales/{got['id']}").json()["promotions"] == [
        {"id": promo["id"], "line": 0, "name": "Ten off", "amount": "10.00"}]
    assert owner.get(f"{API}/promotions").json()[0]["used"] == 1
    _, wrong = offered(till, owner, item, promo, amount="50.00")
    assert wrong["flags"] == ["promotion_differs"]  # the owner may discount, so only the difference shows


def test_an_offer_does_not_count_against_the_manual_discount_limit(signup, app, member):
    owner, till = setup(signup, app)
    cashier = member(owner, "cash@a.com")
    set_till_pin(cashier)
    promo = offer(owner, value="50")
    _, got = offered(till, cashier, goods(owner), promo, amount="50.00")
    assert got["flags"] == []


def test_a_coupon_past_its_limit_is_flagged(signup, app):
    owner, till = setup(signup, app)
    promo = offer(owner, code="SAVE", usage_limit=1)
    item = goods(owner)
    _, first = offered(till, owner, item, promo, coupon_codes=["SAVE"])
    _, second = offered(till, owner, item, promo, coupon_codes=["SAVE"])
    assert first["flags"] == [] and second["flags"] == ["promotion_limit"]
    assert till.get(f"{API}/pos/bootstrap").json()["promotions"][0]["remaining"] == 0


def test_offer_rules_are_validated_and_permissions_apply(signup, app, member):
    owner = signup()
    for bad in [{"kind": "percent", "value": "101"}, {"kind": "buy_get", "value": "100"},
                {"kind": "bundle", "value": "5"}]:
        assert owner.post(f"{API}/promotions", json={"name": "x", **bad}).status_code == 422, bad
    promo = offer(owner)
    cashier = member(owner, "c@a.com")
    assert cashier.post(f"{API}/promotions", json={"name": "x", "kind": "percent", "value": "1"}).status_code == 403
    assert owner.patch(f"{API}/promotions/{promo['id']}", json={"active": False}).status_code == 200
    assert not owner.get(f"{API}/promotions").json()[0]["active"]


def test_campaigns_reach_only_those_who_opted_in(signup, app):
    owner = signup()
    customer(owner, "Yes", email="y@x.com", marketing_email=True)
    customer(owner, "No", email="n@x.com")
    body = {"name": "Sale", "channel": "email", "message": "Come in"}
    assert owner.post(f"{API}/campaigns/preview", json=body).json() == {"recipients": 1}
    r = owner.post(f"{API}/campaigns", json=body)
    assert r.status_code == 201 and r.json()["recipients"] == 1, r.text
    assert [c["name"] for c in owner.get(f"{API}/campaigns").json()] == ["Sale"]


def goods(owner, name="Cola"):
    return product(owner, name, track_stock=False)
