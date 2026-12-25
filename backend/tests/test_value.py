from concurrent.futures import ThreadPoolExecutor

from app.core.ids import new_id
from tests.pos_helpers import API, enrol, methods, pay, product, sale, submit


def shop(signup, app):
    owner = signup()
    item = product(owner, track_stock=False)
    methods(owner, "cash", "terminal", "gift_card", "credit")
    return owner, item, enrol(owner, app)


def authorise(till, owner, method="terminal", amount="100.00", **extra):
    body = {"id": str(new_id()), "method": method, "amount": amount, "cashier_id": owner.user["id"], **extra}
    r = till.post(f"{API}/pos/authorisations", json=body)
    assert r.status_code == 200, r.text
    return body, r.json()


def used(till, owner, item, auth, method="terminal", amount="100.00"):
    body = sale(till, owner, item, tendered="0", payments=[pay(method, amount, authorisation_id=auth["id"])])
    return body, submit(till, body).json()


def gift(till, owner, amount="150", **extra):
    body = {**pay("cash", amount), "cashier_id": owner.user["id"], **extra}
    r = till.post(f"{API}/pos/gift-cards", json=body)
    assert r.status_code == 200, r.text
    return body, r.json()


def balance(till, code):
    return till.get(f"{API}/pos/gift-cards/{code}").json()["balance"]


def test_terminal_approves_declines_and_recovers_a_lost_reply(signup, app):
    owner, item, till = shop(signup, app)
    body, got = authorise(till, owner)
    assert got == {"id": body["id"], "status": "approved", "simulated": True}
    assert till.post(f"{API}/pos/authorisations", json=body).json() == got
    assert till.post(f"{API}/pos/authorisations", json={**body, "amount": "5"}).status_code == 409
    assert authorise(till, owner, simulate="decline")[1]["status"] == "declined"
    pending, got = authorise(till, owner, simulate="timeout")
    assert got["status"] == "pending"
    assert till.get(f"{API}/pos/authorisations/{pending['id']}").json()["status"] == "approved"


def test_only_a_confirmed_payment_counts_and_only_once(signup, app):
    owner, item, till = shop(signup, app)
    declined, _ = authorise(till, owner, simulate="decline")
    body, result = used(till, owner, item, declined)
    assert result["flags"] == ["payment_unconfirmed", "underpaid"]
    assert owner.get(f"{API}/sales/{body['id']}").json()["payments"] == []
    good, _ = authorise(till, owner)
    assert used(till, owner, item, good)[1]["flags"] == []
    assert used(till, owner, item, good)[1]["flags"] == ["payment_unconfirmed", "underpaid"]
    assert till.post(f"{API}/pos/authorisations/{good['id']}/reverse").status_code == 409


def test_gift_card_is_sold_spent_and_never_goes_below_zero(signup, app):
    owner, item, till = shop(signup, app)
    body, card = gift(till, owner)
    assert card["balance"] == "150.00" and len(card["code"]) >= 12
    assert till.post(f"{API}/pos/gift-cards", json=body).json() == card
    first, got = authorise(till, owner, "gift_card", code=card["code"])
    assert got["status"] == "approved" and balance(till, card["code"]) == "50.00"
    assert till.post(f"{API}/pos/authorisations", json=first).json() == got
    assert balance(till, card["code"]) == "50.00"
    assert authorise(till, owner, "gift_card", code=card["code"])[1]["status"] == "declined"
    assert authorise(till, owner, "gift_card", code="NOPE")[1]["status"] == "declined"
    assert used(till, owner, item, first, "gift_card")[1]["flags"] == []
    assert balance(till, card["code"]) == "50.00"


def test_two_tills_cannot_spend_the_same_balance(signup, app):
    owner, item, till = shop(signup, app)
    _, card = gift(till, owner, "100")
    second = enrol(owner, app, "Second")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda t: authorise(t, owner, "gift_card", code=card["code"])[1]["status"],
                                [till, second]))
    assert sorted(results) == ["approved", "declined"] and balance(till, card["code"]) == "0.00"


def test_reversing_an_abandoned_payment_returns_the_money_once(signup, app):
    owner, item, till = shop(signup, app)
    _, card = gift(till, owner)
    body, _ = authorise(till, owner, "gift_card", code=card["code"])
    url = f"{API}/pos/authorisations/{body['id']}/reverse"
    assert till.post(url).json()["status"] == "reversed"
    assert till.post(url).json()["status"] == "reversed"
    assert balance(till, card["code"]) == "150.00"
    assert used(till, owner, item, body, "gift_card")[1]["flags"] == ["payment_unconfirmed", "underpaid"]


def test_customer_credit_is_topped_up_and_spent(signup, app):
    owner, item, till = shop(signup, app)
    buyer = owner.post(f"{API}/customers", json={"name": "Asha", "phone": "07"}).json()
    top = {**pay("cash", "120"), "cashier_id": owner.user["id"]}
    url = f"{API}/pos/customers/{buyer['id']}/topup"
    assert till.post(url, json=top).json() == {"balance": "120.00"}
    assert till.post(url, json=top).json() == {"balance": "120.00"}
    _, got = authorise(till, owner, "credit", customer_id=buyer["id"])
    assert got["status"] == "approved"
    assert owner.get(f"{API}/customers").json()[0]["credit"] == "20.00"


def test_gift_money_cannot_buy_gift_money(signup, app):
    owner, item, till = shop(signup, app)
    r = till.post(f"{API}/pos/gift-cards", json={**pay("gift_card", "10"), "cashier_id": owner.user["id"]})
    assert r.status_code == 422
