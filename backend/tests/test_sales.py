import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import session_scope
from tests.pos_helpers import API, enrol, product, sale, submit


def shop(signup, app, **product_fields):
    owner = signup()
    item = product(owner, sku="COLA", **product_fields)
    warehouse = owner.get(f"{API}/warehouses").json()[0]["id"]
    owner.post(f"{API}/stock/movements", json={"product_id": item["id"], "warehouse_id": warehouse,
                                               "kind": "receive", "quantity": "10", "reason": "x"})
    return owner, item, enrol(owner, app)


def on_hand(owner, item):
    return next(r["quantity"] for r in owner.get(f"{API}/stock/balances").json() if r["product_id"] == item["id"])


def flags(owner, id):
    return sorted(owner.get(f"{API}/sales/{id}").json()["flags"])


def test_a_sale_sent_twice_is_stored_once(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, "2")
    first, again = submit(till, body), submit(till, body)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json() == {"id": body["id"], "flags": []}
    assert len(owner.get(f"{API}/sales").json()) == 1
    assert on_hand(owner, item) == "8.000"
    stored = owner.get(f"{API}/sales/{body['id']}").json()
    assert stored["totals"]["payable"] == "200.00" and stored["lines"][0]["name"] == "Cola"


def test_same_id_with_other_contents_is_kept_for_review(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item)
    submit(till, body)
    r = submit(till, {**body, "tendered": "500.00"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "sale_conflict"
    assert owner.get(f"{API}/sales/{body['id']}").json()["conflicts"] == 1
    assert on_hand(owner, item) == "9.000"


def test_stored_sales_cannot_be_changed(signup, app):
    owner, item, till = shop(signup, app)
    submit(till, sale(till, owner, item))
    for sql in ["UPDATE sales SET tendered = 0", "DELETE FROM sales", "DELETE FROM sale_lines"]:
        with pytest.raises(ProgrammingError, match="permission denied"):
            with session_scope(owner.tenant["id"]) as db:
                db.execute(text(sql))


@pytest.mark.parametrize("make,flag", [
    (dict(price="90"), "price_differs"),
    (dict(components=[{"name": "VAT", "rate": "16"}]), "tax_differs"),
    (dict(quantity="11"), "stock_negative"),
])
def test_disagreements_are_stored_and_flagged(signup, app, make, flag):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, **make)
    assert submit(till, body).json()["flags"] == [flag]
    assert [s["id"] for s in owner.get(f"{API}/sales?flagged=true").json()] == [body["id"]]


def test_wrong_totals_archived_product_underpayment_and_revoked_device(signup, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item)
    body["totals"]["total"] = body["totals"]["payable"] = "1.00"
    body["tendered"] = "0.50"
    owner.post(f"{API}/products/{item['id']}/archive")
    owner.post(f"{API}/pos/devices/{till.device['id']}/revoke")
    assert submit(till, body).status_code == 200
    assert flags(owner, body["id"]) == ["device_revoked", "product_archived", "totals_differ", "underpaid"]


def test_cashier_without_permission_or_discount_right_is_flagged(signup, member, app):
    owner, item, till = shop(signup, app)
    cashier = member(owner, "c@a.com")
    a = sale(till, cashier, item, discount="15")
    assert submit(till, a).json()["flags"] == ["discount_not_permitted"]
    auditor = member(owner, "au@a.com", "Auditor")
    assert submit(till, sale(till, auditor, item)).json()["flags"] == ["cashier_not_permitted"]


def test_bundle_sale_deducts_its_components(signup, app):
    owner, item, till = shop(signup, app)
    pack = product(owner, "Pack", type="bundle", components=[{"product_id": item["id"], "quantity": "3"}])
    submit(till, sale(till, owner, pack, "2"))
    assert on_hand(owner, item) == "4.000"


def test_resolving_clears_the_review_list(signup, member, app):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item, price="90")
    submit(till, body)
    assert member(owner, "c@a.com").post(f"{API}/sales/{body['id']}/resolve", json={"note": "ok"}).status_code == 403
    assert owner.post(f"{API}/sales/{body['id']}/resolve", json={"note": "Old price label"}).status_code == 200
    assert owner.get(f"{API}/sales?flagged=true").json() == []
    assert flags(owner, body["id"]) == ["price_differs"]


def test_other_business_and_other_branch_cannot_see_sales(signup, member, org, app):
    owner = signup()
    o = org(owner)  # creates the registers, so it must run before enrolment
    item = product(owner)
    till = enrol(owner, app)
    body = sale(till, owner, item)
    submit(till, body)
    assert signup("owner@b.com").get(f"{API}/sales/{body['id']}").status_code == 404
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b2"])
    assert manager.get(f"{API}/sales").json() == []
    assert manager.get(f"{API}/sales/{body['id']}").status_code == 404


def test_receipts_are_sent_simulated_and_reprints_audited(signup, app, client):
    owner, item, till = shop(signup, app)
    body = sale(till, owner, item)
    submit(till, body)
    r = till.post(f"{API}/pos/sales/{body['id']}/receipt", json={"channel": "email", "to": "a@b.com"})
    assert r.status_code == 200 and r.json() == {"simulated": True}
    mail = client.get(f"{API}/dev/outbox").json()[0]
    assert body["number"] in mail["body"] and "100.00" in mail["body"]
    assert owner.post(f"{API}/sales/{body['id']}/reprint").status_code == 200
    actions = [e["action"] for e in owner.get(f"{API}/audit?entity_type=sale").json()["items"]]
    assert actions[:2] == ["sale.reprint", "sale.send_receipt"]


def test_tax_rates_change_at_the_business_local_midnight(signup, app):
    owner = signup()  # Africa/Nairobi, three hours ahead of UTC
    vat = lambda rate: [{"name": "VAT", "rate": rate}]
    category = owner.post(f"{API}/tax-categories", json={"name": "Std", "effective_from": "2020-01-01",
                                                         "components": vat("10")}).json()["id"]
    r = owner.post(f"{API}/tax-categories/{category}/rates",
                   json={"effective_from": "2021-01-01", "components": vat("16")})
    assert r.status_code == 201, r.text
    item = product(owner, tax_category_id=category, track_stock=False)
    till = enrol(owner, app)
    body = sale(till, owner, item, components=[{"name": "VAT", "rate": "16"}])
    body["sold_at"] = "2020-12-31T22:00:00Z"
    assert submit(till, body).json()["flags"] == []


def test_a_tiny_weighed_bundle_still_syncs(signup, app):
    owner, item, till = shop(signup, app)
    pack = product(owner, "Pinch", type="bundle", components=[{"product_id": item["id"], "quantity": "0.001"}])
    assert submit(till, sale(till, owner, pack, "0.001")).status_code == 200


def test_small_discounts_need_nobody_and_large_ones_or_new_prices_need_an_approver(signup, member, app):
    owner, item, till = shop(signup, app)
    cashier = member(owner, "c@a.com")
    flags_of = lambda **kw: submit(till, sale(till, cashier, item, **kw)).json()["flags"]
    assert flags_of(discount="10") == []
    assert flags_of(order_discount="11") == ["discount_not_permitted"]
    assert flags_of(discount="11", approved_by=owner.user["id"]) == []
    assert flags_of(discount="11", approved_by=cashier.user["id"]) == ["discount_not_permitted"]
    override = sale(till, cashier, item, price="70")
    override["lines"][0]["override"] = True
    assert submit(till, override).json()["flags"] == ["override_not_permitted"]
    approved = sale(till, cashier, item, price="70", approved_by=owner.user["id"])
    approved["lines"][0]["override"] = True
    assert submit(till, approved).json()["flags"] == []


def test_the_discount_limit_is_the_business_setting(signup, member, app):
    owner, item, till = shop(signup, app)
    assert owner.put(f"{API}/settings/pos.discount_limit_percent", json={"value": 0}).status_code == 200
    body = sale(till, member(owner, "c@a.com"), item, discount="1")
    assert submit(till, body).json()["flags"] == ["discount_not_permitted"]
    assert till.get(f"{API}/pos/bootstrap").json()["discount_limit_percent"] == 0


def test_tax_dates_follow_the_branch_clock(signup, app):
    owner = signup()  # the business is in Nairobi
    branch = owner.get(f"{API}/branches").json()[0]["id"]
    assert owner.patch(f"{API}/branches/{branch}", json={"timezone": "Pacific/Auckland"}).status_code == 200
    vat = lambda rate: [{"name": "VAT", "rate": rate}]
    category = owner.post(f"{API}/tax-categories", json={"name": "Std", "effective_from": "2020-01-01",
                                                         "components": vat("10")}).json()["id"]
    owner.post(f"{API}/tax-categories/{category}/rates",
               json={"effective_from": "2021-01-01", "components": vat("16")})
    item = product(owner, tax_category_id=category, track_stock=False)
    till = enrol(owner, app)
    body = sale(till, owner, item, components=vat("16"))
    body["sold_at"] = "2020-12-31T12:00:00Z"  # already January in Auckland
    assert submit(till, body).json()["flags"] == []
    assert till.get(f"{API}/pos/bootstrap").json()["tenant"]["timezone"] == "Pacific/Auckland"
