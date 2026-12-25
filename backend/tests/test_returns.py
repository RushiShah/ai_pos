from app.core.ids import new_id
from tests.pos_helpers import API, enrol, pay, product, sale, set_till_pin, submit
from tests.test_shifts import close, open_shift, report


def shop(signup, app, price="100", **extra):
    owner = signup()
    item = product(owner, price=price, **extra)
    return owner, item, enrol(owner, app)


def sold(owner, item, till, quantity="2", **extra):
    body = sale(till, owner, item, quantity=quantity, **extra)
    r = submit(till, body)
    assert r.status_code == 200, r.text
    return body


def give_back(till, who, body, quantity="1", refunds=None, line=0, disposition="stock", **extra):
    request = {"id": str(new_id()), "sale_id": body["id"], "cashier_id": who.user["id"], "reason": "Faulty",
               "lines": [{"line": line, "quantity": quantity, "disposition": disposition}],
               "refunds": refunds if refunds is not None else [{"method": "cash", "amount": "100"}], **extra}
    return till.post(f"{API}/pos/returns", json=request)


def lookup(till, body):
    return till.get(f"{API}/pos/returns/sale/{body['number']}").json()


def stock(owner, item):
    names = {w["id"]: w["name"] for w in owner.get(f"{API}/warehouses").json()}
    return {names[r["warehouse_id"]]: r["quantity"] for r in owner.get(f"{API}/stock/balances").json()
            if r["product_id"] == item["id"]}


def test_a_return_puts_goods_and_money_back_and_leaves_the_sale_alone(signup, app):
    owner, item, till = shop(signup, app)
    shift = open_shift(till, owner)
    body = sold(owner, item, till, shift_id=shift)
    found = lookup(till, body)
    assert found["lines"][0]["returnable"] == "2" and found["paid"] == [{"method": "cash", "amount": "200.00"}]
    r = give_back(till, owner, body)
    assert r.status_code == 200, r.text
    assert r.json()["number"] == "CN-000001" and r.json()["total"] == "100.00"
    assert "CN-000001" in r.json()["text"] and body["number"] in r.json()["text"]
    assert lookup(till, body)["lines"][0]["returnable"] == "1"
    detail = owner.get(f"{API}/sales/{body['id']}").json()
    assert detail["total"] == "200.0000" or detail["total"] == "200.00"
    assert detail["returns"][0]["number"] == "CN-000001" and detail["balance"] == "0.00"
    z = report(owner, shift)
    assert z["expected"] == "600.00" and z["refunds"] == [{"method": "cash", "amount": "100.00", "count": 1}]
    assert list(stock(owner, item).values()) == ["-1.000"]


def test_no_more_than_was_sold_can_come_back_and_a_resend_counts_once(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till)
    first = str(new_id())
    assert give_back(till, owner, body, id=first).status_code == 200
    assert give_back(till, owner, body, id=first).json()["number"] == "CN-000001"
    assert give_back(till, owner, body).status_code == 200
    r = give_back(till, owner, body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "too_many"


def test_refunds_follow_what_was_paid_including_discounts(signup, app):
    owner, item, till = shop(signup, app, price="10")
    body = sold(owner, item, till, quantity="3", order_discount="1")  # 29.00 for three
    amounts = []
    for _ in range(3):
        q = till.post(f"{API}/pos/returns/quote", json={"sale_id": body["id"], "cashier_id": owner.user["id"],
                                                        "lines": [{"line": 0, "quantity": "1"}]}).json()
        amounts.append(q["money"])
        assert give_back(till, owner, body, refunds=q["suggested"]).status_code == 200
    assert sorted(amounts) == ["9.66", "9.67", "9.67"]


def test_the_refund_must_be_exact_and_go_back_the_way_it_was_paid(signup, app, member):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till, tendered="0", payments=[pay("card", "200")])
    set_till_pin(owner)
    assert give_back(till, owner, body, refunds=[{"method": "card", "amount": "90"}]).status_code == 422
    cashier = member(owner, "c@a.com", role="Cashier")
    pin = {"approved_by": owner.user["id"], "pin": "482913"}
    cash = [{"method": "cash", "amount": "100"}]
    card = [{"method": "card", "amount": "100"}]
    r = give_back(till, cashier, body, refunds=card)  # no refund permission: every amount needs a manager
    assert r.status_code == 403 and r.json()["error"]["code"] == "approval_needed"
    assert give_back(till, cashier, body, refunds=card, approved_by=owner.user["id"], pin="000000").status_code == 403
    assert give_back(till, cashier, body, refunds=card, **pin).status_code == 200
    owner.put(f"{API}/settings/returns.cashier_limit", json={"value": "500"})
    r = give_back(till, cashier, body, refunds=cash)  # paid by card, so cash needs a manager
    assert r.json()["error"]["code"] == "approval_needed"
    assert give_back(till, cashier, body, refunds=cash, **pin).status_code == 200


def test_old_sales_need_a_manager_and_some_goods_never_come_back(signup, app, member):
    owner, item, till = shop(signup, app)
    set_till_pin(owner)
    owner.put(f"{API}/settings/returns.cashier_limit", json={"value": "500"})
    owner.put(f"{API}/settings/returns.window_days", json={"value": 7})
    old = sold(owner, item, till, sold_at="2020-01-01T10:00:00Z")
    cashier = member(owner, "c@a.com", role="Cashier")
    assert give_back(till, cashier, old).json()["error"]["code"] == "approval_needed"
    assert give_back(till, cashier, old, approved_by=owner.user["id"], pin="482913").status_code == 200
    final = product(owner, name="Voucher", price="100", returnable=False)
    body = sold(owner, final, till)
    r = give_back(till, owner, body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_returnable"


def test_goods_can_go_to_quarantine_or_be_written_off(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till)
    give_back(till, owner, body, disposition="quarantine")
    give_back(till, owner, body, disposition="damaged")
    levels = stock(owner, item)
    assert levels["Quarantine"] == "1.000" and [v for k, v in levels.items() if k != "Quarantine"] == ["-2.000"]
    later = sold(owner, item, till, quantity="1")  # selling never takes from quarantine
    assert stock(owner, item)["Quarantine"] == "1.000" and later


def test_credit_can_be_given_instead_and_a_balance_is_cancelled_first(signup, app):
    owner, item, till = shop(signup, app)
    customer = {"id": str(new_id()), "name": "Asha"}
    body = sold(owner, item, till, tendered="50", payments=[pay("cash", "50")], customer=customer,
                approved_by=owner.user["id"])
    found = lookup(till, body)
    assert found["owed"] == "150.00"
    r = give_back(till, owner, body, refunds=[])  # worth 100, less than is owed
    assert r.status_code == 200, r.text
    assert owner.get(f"{API}/sales/{body['id']}").json()["balance"] == "50.00"
    r = give_back(till, owner, body, refunds=[{"method": "credit", "amount": "50"}])
    assert r.status_code == 200, r.text
    assert owner.get(f"{API}/customers").json()[0]["credit"] == "50.00"
    assert owner.get(f"{API}/sales/{body['id']}").json()["balance"] == "0.00"
    assert owner.get(f"{API}/sales?unpaid=true").json() == []


def test_money_spent_from_a_gift_card_goes_back_onto_it(signup, app):
    owner, item, till = shop(signup, app)
    owner.put(f"{API}/settings/payments.methods", json={"value": ["cash", "gift_card"]})
    card = till.post(f"{API}/pos/gift-cards", json={**pay("cash", "300"), "cashier_id": owner.user["id"]}).json()
    hold = str(new_id())
    till.post(f"{API}/pos/authorisations", json={"id": hold, "method": "gift_card", "amount": "200",
                                                 "cashier_id": owner.user["id"], "code": card["code"]})
    body = sold(owner, item, till, tendered="0",
                payments=[pay("gift_card", "200", authorisation_id=hold)])
    r = give_back(till, owner, body, refunds=[{"method": "gift_card", "amount": "100"}])
    assert r.status_code == 200, r.text
    assert till.get(f"{API}/pos/gift-cards/{card['code']}").json()["balance"] == "200.00"


def test_an_exchange_takes_only_the_difference(signup, app):
    owner, item, till = shop(signup, app)
    dearer = product(owner, name="Juice", price="150", track_stock=False)
    shift = open_shift(till, owner)
    body = sold(owner, item, till, quantity="1", shift_id=shift)
    new = sale(till, owner, dearer, tendered="50", shift_id=shift,
               payments=[pay("exchange", "100"), pay("cash", "50")])
    r = give_back(till, owner, body, refunds=[{"method": "exchange", "amount": "100"}], sale=new)
    assert r.status_code == 200, r.text
    assert r.json()["sale"]["flags"] == []
    d = owner.get(f"{API}/sales/{new['id']}").json()
    assert d["balance"] == "0.00" and [(p["method"], p["amount"]) for p in d["payments"]] == [
        ("exchange", "100.00"), ("cash", "50.00")]
    assert report(owner, shift)["expected"] == "650.00"  # 500 float, 100 then 50 cash


def test_an_exchange_that_does_not_add_up_changes_nothing(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till, quantity="1")
    new = sale(till, owner, item, tendered="0", payments=[pay("exchange", "90")])
    r = give_back(till, owner, body, refunds=[{"method": "exchange", "amount": "100"}], sale=new)
    assert r.status_code == 422
    assert lookup(till, body)["lines"][0]["returnable"] == "1"
    assert owner.get(f"{API}/sales/{new['id']}").status_code == 404


def test_cancelling_an_order_gives_its_deposit_back(signup, app):
    owner, item, till = shop(signup, app)
    owner.put(f"{API}/settings/sales.orders_enabled", json={"value": True})
    shift = open_shift(till, owner)
    order = till.post(f"{API}/pos/documents", json={
        "kind": "order", "cashier_id": owner.user["id"], "total": "200.00",
        "lines": [{"product_id": item["id"], "name": item["name"], "quantity": "2", "unit_price": "100"}]}).json()
    till.post(f"{API}/pos/documents/{order['id']}/deposit", json={**pay("cash", "80"), "cashier_id": owner.user["id"]})
    r = till.post(f"{API}/pos/documents/{order['id']}/refund", json={"cashier_id": owner.user["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled" and report(owner, shift)["expected"] == "500.00"
    again = till.post(f"{API}/pos/documents/{order['id']}/refund", json={"cashier_id": owner.user["id"]})
    assert again.status_code == 200 and report(owner, shift)["expected"] == "500.00"


def test_the_settlement_report_takes_refunds_off(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till)
    give_back(till, owner, body)
    rows = owner.get(f"{API}/payments/report").json()["rows"]
    assert [(r["method"], r["amount"], r["refunded"]) for r in rows] == [("cash", "200.00", "100.00")]


def test_another_business_cannot_find_or_return_a_sale(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till)
    other = signup("b@b.com", business_name="Other")
    theirs = enrol(other, app)
    assert theirs.get(f"{API}/pos/returns/sale/{body['number']}").status_code == 404
    assert give_back(theirs, other, body).status_code == 404


def test_a_resent_return_still_names_the_new_gift_card_and_balances_stay_right_on_receipts(signup, app):
    owner, item, till = shop(signup, app)
    body = sold(owner, item, till, tendered="0", payments=[pay("card", "200")])
    first = str(new_id())
    card = [{"method": "gift_card", "amount": "100"}]
    text = give_back(till, owner, body, id=first, refunds=card).json()["text"]
    code = next(line for line in text.splitlines() if line.startswith("Gift card ") and ":" not in line)
    assert code in give_back(till, owner, body, id=first, refunds=card).json()["text"]
    assert till.get(f"{API}/pos/gift-cards/{code.split()[-1]}").json()["balance"] == "100.00"
    part = sold(owner, item, till, tendered="0", payments=[pay("card", "150")], approved_by=owner.user["id"],
                customer={"id": str(new_id()), "name": "Ben"})
    give_back(till, owner, part, refunds=[{"method": "card", "amount": "50"}])
    assert "Balance due" not in owner.post(f"{API}/sales/{part['id']}/reprint").json()["text"]
