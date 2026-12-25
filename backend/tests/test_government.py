from datetime import date, timedelta

from app.core.ids import new_id
from app.localization.formats import address_lines
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit
from tests.test_restaurant import get, post

GSTIN, BUYER = "27AAPFU0939F1ZV", "29AAGCB7383J1Z4"


def business(signup, app, country, currency, **registration):
    owner = signup(country=country, currency=currency)
    set_till_pin(owner)
    till = enrol(owner, app)
    owner.put(f"{API}/settings/sales.invoices_enabled", json={"value": True})
    entity = get(owner, "/legal-entities")[0]
    if registration:
        r = owner.patch(f"{API}/legal-entities/{entity['id']}", json={"tax_registrations": [registration]})
        assert r.status_code == 200, r.text
    return owner, till


def sold(owner, till, price="100", taxes=(), currency="INR"):
    item = product(owner, price=price, track_stock=False)
    body = sale(till, owner, item, components=taxes) | {"currency": currency}
    assert submit(till, body).status_code in (200, 201)
    return body


def test_an_address_is_laid_out_the_way_the_country_writes_it():
    address = {"city": "Austin", "line1": "1 Main St", "postcode": "78701", "region": "TX"}
    assert address_lines("US", address) == ["1 Main St", "Austin, TX 78701"]
    assert address_lines("GB", address) == ["1 Main St", "Austin", "TX", "78701"]
    assert address_lines("IN", address) == ["1 Main St", "Austin 78701", "TX"]
    assert address_lines("KE", {"street": "Moi Avenue"}) == ["Moi Avenue"]  # keys we do not know are kept


def test_an_indian_invoice_gets_a_reference_from_the_government_once(signup, app):
    owner, till = business(signup, app, "IN", "INR", type="GSTIN", number=GSTIN)
    body = sold(owner, till, "60000")
    r = owner.post(f"{API}/government/e-invoice", json={"sale_id": body["id"]})
    assert r.status_code == 422  # no invoice yet
    post(owner, f"/sales/{body['id']}/invoice", {"name": "Buyer Ltd", "tax_number": BUYER})
    filed = post(owner, "/government/e-invoice", {"sale_id": body["id"]}, 201)
    assert filed["simulated"] and filed["status"] == "accepted" and len(filed["reference"]) == 64
    assert post(owner, "/government/e-invoice", {"sale_id": body["id"]}, 201)["reference"] == filed["reference"]
    move = post(owner, "/government/e-way-bill",
                {"sale_id": body["id"], "vehicle": "MH12AB1234", "distance_km": 450}, 201)
    assert len(move["reference"]) == 12 and move["valid_until"] == str(date.today() + timedelta(days=3))
    assert [f["kind"] for f in get(owner, "/government/filings")] == ["e_way_bill", "e_invoice"]
    assert owner.get(f"{API}/government/vat-return", params={"from": "2026-01-01", "to": "2026-03-31"}).status_code == 409


def test_a_uk_vat_return_is_worked_out_and_sent_once(signup, app):
    owner, till = business(signup, app, "GB", "GBP", type="VAT", number="GB123456789")
    category = post(owner, "/expense-categories", {"name": "Rent"}, 201)
    branch = get(owner, "/branches")[0]["id"]
    post(owner, "/expenses", {"id": str(new_id()), "branch_id": branch, "category_id": category["id"], "amount": "60", "tax_amount": "10",
                              "spent_on": str(date.today()), "method": "bank"}, 201)
    sold(owner, till, "100", [{"name": "VAT", "rate": "20", "compound": False}], "GBP")
    period = {"from": str(date.today().replace(day=1)), "to": str(date.today())}
    boxes = get(owner, "/government/vat-return", **period)["boxes"]
    assert (boxes["1"], boxes["4"], boxes["5"], boxes["6"], boxes["7"]) == ("20.00", "10.00", "10.00", "100.00", "50.00")
    filed = post(owner, "/government/vat-return", period, 201)
    assert filed["reference"] and filed["status"] == "accepted"
    assert owner.post(f"{API}/government/vat-return", json=period).status_code == 409
