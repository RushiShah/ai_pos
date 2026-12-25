import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import session_scope
from app.core.ids import new_id
from tests.pos_helpers import API, enrol, methods, pay, product, sale, submit


def shop(signup, app):
    owner = signup()
    item = product(owner, track_stock=False)
    return owner, item, enrol(owner, app)


def detail(owner, body):
    return owner.get(f"{API}/sales/{body['id']}").json()


def taken(detail_):
    return [(p["method"], p["amount"]) for p in detail_["payments"]]


def test_a_sale_without_a_payment_list_is_one_cash_payment(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, tendered="500")
    submit(till, body)
    d = detail(owner, body)
    assert taken(d) == [("cash", "100.00")] and d["balance"] == "0.00"


def test_split_payments_are_each_recorded_once(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, tendered="50",
                payments=[pay("cash", "40"), pay("card", "60", reference="TX9")])
    assert submit(till, body).json()["flags"] == []
    submit(till, body)
    d = detail(owner, body)
    assert taken(d) == [("cash", "40.00"), ("card", "60.00")] and d["balance"] == "0.00"
    assert d["payments"][1]["reference"] == "TX9"


@pytest.mark.parametrize("payments,tendered,flags", [
    ([pay("card", "90")], "0", ["underpaid"]),
    ([pay("card", "110")], "0", ["overpaid"]),
    ([pay("cash", "100")], "20", ["underpaid"]),
    ([pay("qr", "100")], "0", ["method_not_allowed"]),
])
def test_payments_that_do_not_add_up_are_flagged(signup, app, payments, tendered, flags):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, tendered=tendered, payments=payments)
    assert submit(till, body).json()["flags"] == flags


def test_methods_are_chosen_per_branch_and_reach_the_till(signup, app):
    owner, item, till = shop(signup, app)
    assert [m["key"] for m in till.get(f"{API}/pos/bootstrap").json()["payment_methods"]] == ["cash", "card"]
    methods(owner, "cash", "bank", "Meal voucher")
    owner.put(f"{API}/settings/payments.require_reference", json={"value": ["bank"]})
    got = till.get(f"{API}/pos/bootstrap").json()["payment_methods"]
    assert got == [{"key": "cash", "name": "Cash", "needs_reference": False},
                   {"key": "bank", "name": "Bank transfer", "needs_reference": True},
                   {"key": "Meal voucher", "name": "Meal voucher", "needs_reference": False}]


def test_part_payment_needs_a_customer_and_permission_then_is_paid_off(signup, member, app):
    owner, item, till = shop(signup, app)
    cashier = member(owner, "c@a.com")
    buyer = {"id": str(new_id()), "name": "Asha", "phone": "07"}
    part = lambda who, **kw: sale(till, who, item, tendered="30", payments=[pay("cash", "30")], **kw)
    assert submit(till, part(owner)).json()["flags"] == ["underpaid"]
    assert submit(till, part(cashier, customer=buyer)).json()["flags"] == ["underpaid"]
    body = part(cashier, customer=buyer, approved_by=owner.user["id"])
    assert submit(till, body).json()["flags"] == []
    assert detail(owner, body)["balance"] == "70.00"
    assert body["id"] in [s["id"] for s in owner.get(f"{API}/sales?unpaid=true").json()]

    later = pay("card", "70")
    url = f"{API}/sales/{body['id']}/payments"
    assert cashier.post(url, json={**later, "amount": "71"}).status_code == 422
    assert cashier.post(url, json=later).json() == {"balance": "0.00"}
    assert cashier.post(url, json=later).json() == {"balance": "0.00"}
    assert taken(detail(owner, body)) == [("cash", "30.00"), ("card", "70.00")]


def test_a_balance_can_be_paid_at_the_till(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, tendered="30", payments=[pay("cash", "30")],
                customer={"id": str(new_id()), "name": "Asha", "phone": "07"})
    submit(till, body)
    owed = till.get(f"{API}/pos/balances").json()
    assert [(o["number"], o["customer"], o["balance"]) for o in owed] == [(body["number"], "Asha", "70.00")]
    r = till.post(f"{API}/pos/sales/{body['id']}/payments", json={**pay("cash", "70"), "cashier_id": owner.user["id"]})
    assert r.json() == {"balance": "0.00"}
    assert till.get(f"{API}/pos/balances").json() == []


def test_money_records_cannot_be_rewritten(signup, app):
    owner, item, till = shop(signup, app)
    submit(till, sale(till, owner, item))
    for sql in ["UPDATE payments SET amount = 0", "DELETE FROM payments"]:
        with pytest.raises(ProgrammingError, match="permission denied"):
            with session_scope(owner.tenant["id"]) as db:
                db.execute(text(sql))


def test_an_order_deposit_counts_when_it_becomes_a_sale(signup, app):
    owner, item, till = shop(signup, app)
    owner.put(f"{API}/settings/sales.orders_enabled", json={"value": True})
    order = till.post(f"{API}/pos/documents", json={
        "kind": "order", "cashier_id": owner.user["id"], "total": "100.00",
        "lines": [{"product_id": item["id"], "name": item["name"], "quantity": "1", "unit_price": "100"}]}).json()
    url = f"{API}/pos/documents/{order['id']}/deposit"
    deposit = {**pay("cash", "25"), "cashier_id": owner.user["id"]}
    assert till.post(url, json={**deposit, "amount": "101"}).status_code == 422
    assert till.post(url, json=deposit).json()["deposit"] == "25.00"
    assert till.post(url, json=deposit).json()["deposit"] == "25.00"
    assert owner.post(f"{API}/documents/{order['id']}/cancel").status_code == 409
    body = sale(till, owner, item, document_id=order["id"], tendered="75", payments=[pay("cash", "75")])
    assert submit(till, body).json()["flags"] == []
    d = detail(owner, body)
    assert taken(d) == [("cash", "25.00"), ("cash", "75.00")] and d["balance"] == "0.00"


def test_settlement_report_totals_each_method_with_its_fee(signup, member, app):
    owner, item, till = shop(signup, app)
    r = owner.put(f"{API}/settings/payments.fees", json={"value": {"card": "2.5"}})
    assert r.status_code == 200, r.text
    for _ in range(2):
        submit(till, sale(till, owner, item, tendered="0", payments=[pay("card", "100", reference="R")]))
    submit(till, sale(till, owner, item))
    report = owner.get(f"{API}/payments/report").json()
    rows = {r["method"]: (r["count"], r["amount"], r["fee"]) for r in report["rows"]}
    assert rows == {"card": (2, "200.00", "5.00"), "cash": (1, "100.00", "0.00")}
    assert len(report["items"]) == 3
    assert member(owner, "w@a.com", "Kitchen Staff").get(f"{API}/payments/report").status_code == 403
    assert signup("o@b.com").get(f"{API}/payments/report").json()["rows"] == []


def test_the_receipt_shows_how_it_was_paid_and_what_is_owed(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, tendered="10", payments=[pay("cash", "10"), pay("card", "20", reference="TX1")],
                customer={"id": str(new_id()), "name": "Asha", "phone": "07"})
    submit(till, body)
    text_ = owner.post(f"{API}/sales/{body['id']}/reprint").json()["text"]
    assert "Cash 10.00" in text_ and "Card 20.00 (TX1)" in text_ and "Balance due 70.00" in text_


def test_a_deposit_larger_than_the_sale_is_flagged(signup, app):
    owner, item, till = shop(signup, app)
    owner.put(f"{API}/settings/sales.orders_enabled", json={"value": True})
    order = till.post(f"{API}/pos/documents", json={
        "kind": "order", "cashier_id": owner.user["id"], "total": "200.00",
        "lines": [{"product_id": item["id"], "name": item["name"], "quantity": "2", "unit_price": "100"}]}).json()
    till.post(f"{API}/pos/documents/{order['id']}/deposit",
              json={**pay("cash", "150"), "cashier_id": owner.user["id"]})
    body = sale(till, owner, item, document_id=order["id"], tendered="0")
    assert submit(till, body).json()["flags"] == ["overpaid"]
