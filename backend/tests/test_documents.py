import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import session_scope
from tests.pos_helpers import API, enrol, product, sale, submit


def setup(signup, app):
    owner = signup()
    item = product(owner, track_stock=False)
    return owner, item, enrol(owner, app)


def quote(till, owner, item, kind="quote", price="100", **extra):
    body = {"kind": kind, "cashier_id": owner.user["id"], "note": "",
            "lines": [{"product_id": item["id"], "name": item["name"], "quantity": "2", "unit_price": price}],
            "total": "200.00", **extra}
    return till.post(f"{API}/pos/documents", json=body)


def test_quote_keeps_its_price_and_converts_once(signup, app):
    owner, item, till = setup(signup, app)
    q = quote(till, owner, item).json()
    assert q["number"] == "Q-000001" and quote(till, owner, item).json()["number"] == "Q-000002"
    assert owner.patch(f"{API}/products/{item['id']}", json={"price": "120"}).status_code == 200
    open_docs = till.get(f"{API}/pos/documents").json()
    assert [d["number"] for d in open_docs] == ["Q-000002", "Q-000001"]
    assert open_docs[1]["lines"][0]["unit_price"] == "100"
    first = sale(till, owner, item, quantity="2", price="100", document_id=q["id"])
    assert submit(till, first).json()["flags"] == []
    again = sale(till, owner, item, quantity="2", price="100", document_id=q["id"])
    assert submit(till, again).json()["flags"] == ["document_already_used", "price_differs"]
    assert [d["number"] for d in till.get(f"{API}/pos/documents").json()] == ["Q-000002"]
    assert {d["number"]: d["status"] for d in owner.get(f"{API}/documents").json()}["Q-000001"] == "converted"


def test_a_quote_cannot_make_up_prices_the_list_never_had(signup, member, app):
    owner, item, till = setup(signup, app)
    cashier = member(owner, "c@a.com")
    assert quote(till, cashier, item, price="1").status_code == 403
    assert quote(till, cashier, item).status_code == 201
    assert quote(till, cashier, item, price="1", approved_by=owner.user["id"]).status_code == 201


def test_cancelled_and_expired_quotes_give_no_price(signup, app):
    owner, item, till = setup(signup, app)
    q = quote(till, owner, item, price="90").json()
    assert owner.post(f"{API}/documents/{q['id']}/cancel").status_code == 200
    assert till.get(f"{API}/pos/documents").json() == []
    body = sale(till, owner, item, price="90", document_id=q["id"])
    assert submit(till, body).json()["flags"] == ["document_already_used", "price_differs"]
    assert owner.put(f"{API}/settings/sales.quote_valid_days", json={"value": 1}).status_code == 200
    q = quote(till, owner, item, price="90").json()
    body = sale(till, owner, item, price="90", document_id=q["id"])
    body["sold_at"] = "2030-01-01T00:00:00Z"
    assert "price_differs" in submit(till, body).json()["flags"]


def test_orders_and_invoices_are_off_until_switched_on(signup, app):
    owner, item, till = setup(signup, app)
    assert quote(till, owner, item, kind="order").status_code == 403
    body = sale(till, owner, item)
    submit(till, body)
    assert owner.post(f"{API}/sales/{body['id']}/invoice", json={"name": "Asha"}).status_code == 403
    for key in ("sales.orders_enabled", "sales.invoices_enabled"):
        assert owner.put(f"{API}/settings/{key}", json={"value": True}).status_code == 200
    data = till.get(f"{API}/pos/bootstrap").json()
    assert data["orders_enabled"] is True
    assert quote(till, owner, item, kind="order").json()["number"] == "SO-000001"


def test_invoice_numbers_run_without_gaps_and_a_sale_gets_one(signup, app):
    owner, item, till = setup(signup, app)
    owner.put(f"{API}/settings/sales.invoices_enabled", json={"value": True})
    bodies = [sale(till, owner, item), sale(till, owner, item)]
    for b in bodies:
        submit(till, b)
    make = lambda b, name: owner.post(f"{API}/sales/{b['id']}/invoice", json={"name": name, "tax_number": "P1"})
    first = make(bodies[0], "Asha").json()
    assert first["number"] == "INV-000001"
    assert make(bodies[0], "Someone else").json() == first
    assert make(bodies[1], "Ben").json()["number"] == "INV-000002"
    for part in ("INV-000001", "Asha", "P1", "Cola", "100.00"):
        assert part in first["text"]
    assert owner.get(f"{API}/sales/{bodies[0]['id']}").json()["invoice"] == "INV-000001"
    with pytest.raises(ProgrammingError, match="permission denied"):
        with session_scope(owner.tenant["id"]) as db:
            db.execute(text("DELETE FROM invoices"))


def test_a_sale_with_none_of_the_quoted_items_leaves_the_quote_open(signup, app):
    owner, item, till = setup(signup, app)
    q = quote(till, owner, item).json()
    other = product(owner, "Pen", track_stock=False)
    assert submit(till, sale(till, owner, other, document_id=q["id"])).json()["flags"] == []
    assert [d["number"] for d in till.get(f"{API}/pos/documents").json()] == [q["number"]]


def test_the_quoted_quantity_cannot_be_stretched_over_two_lines(signup, app):
    owner, item, till = setup(signup, app)
    q = quote(till, owner, item, price="100").json()  # two units
    owner.patch(f"{API}/products/{item['id']}", json={"price": "120"})
    body = sale(till, owner, item, quantity="2", price="100", document_id=q["id"])
    body["lines"].append(dict(body["lines"][0]))
    assert "price_differs" in submit(till, body).json()["flags"]


def test_a_sales_fingerprint_ignores_fields_it_never_set(signup, app):
    from app.sales.ingest import canonical
    from app.sales.schemas import SaleIn

    owner, item, till = setup(signup, app)
    text_ = canonical(SaleIn.model_validate(sale(till, owner, item)))
    assert "document_id" not in text_ and "override" not in text_
