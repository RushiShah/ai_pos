from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, submit


def add(c, **body):
    return c.post(f"{API}/customers", json={"name": "Asha", "phone": "0700111222", **body})


def test_customers_are_created_searched_edited_and_kept_unique_by_phone(signup, member):
    owner = signup()
    created = add(owner).json()
    assert created["tax_exempt"] is False
    assert add(owner, name="Other").status_code == 409
    assert [c["name"] for c in owner.get(f"{API}/customers?search=0700").json()] == ["Asha"]
    r = owner.patch(f"{API}/customers/{created['id']}", json={"price_group": "trade", "tax_exempt": True})
    assert r.status_code == 200 and r.json()["price_group"] == "trade" and r.json()["name"] == "Asha"
    assert owner.post(f"{API}/customers/{created['id']}/archive").status_code == 200
    assert owner.get(f"{API}/customers").json() == []
    assert add(member(owner, "w@a.com", "Kitchen Staff")).status_code == 403
    assert signup("other@b.com").get(f"{API}/customers").json() == []


def test_customer_added_at_an_offline_till_is_created_once(signup, app):
    owner = signup()
    item = product(owner, track_stock=False)
    till = enrol(owner, app)
    new = {"id": str(new_id()), "name": "Ben", "phone": "0711"}
    body = sale(till, owner, item, customer=new)
    submit(till, body), submit(till, body)
    submit(till, sale(till, owner, item, customer={"id": str(new_id()), "name": "Ben K", "phone": "0711"}))
    rows = owner.get(f"{API}/customers").json()
    assert [(c["id"], c["name"]) for c in rows] == [(new["id"], "Ben")]
    sales = owner.get(f"{API}/sales").json()
    assert {s["customer_id"] for s in sales} == {new["id"]}
    assert [s["customer"] for s in sales] == ["Ben K", "Ben"]  # each sale keeps the name as typed


def test_group_price_and_tax_exemption_are_expected_by_the_server(signup, app):
    owner = signup()
    category = owner.post(f"{API}/tax-categories", json={
        "name": "Std", "effective_from": "2020-01-01", "components": [{"name": "VAT", "rate": "16"}]}).json()["id"]
    item = product(owner, tax_category_id=category, track_stock=False)
    lid = owner.post(f"{API}/price-lists", json={"name": "Trade", "customer_group": "trade"}).json()["id"]
    owner.put(f"{API}/price-lists/{lid}/prices", json=[{"product_id": item["id"], "price": "90"}])
    buyer = add(owner, price_group="trade", tax_exempt=True).json()
    till = enrol(owner, app)
    ref = {"id": buyer["id"], "name": "Asha", "phone": buyer["phone"]}
    assert submit(till, sale(till, owner, item, price="90", customer=ref)).json()["flags"] == []
    vat = [{"name": "VAT", "rate": "16"}]
    assert submit(till, sale(till, owner, item, components=vat, customer=ref)).json()["flags"] == [
        "price_differs", "tax_differs"]
    data = till.get(f"{API}/pos/bootstrap").json()
    assert data["customers"] == [{"id": buyer["id"], "name": "Asha", "phone": "0700111222",
                                  "price_group": "trade", "tax_exempt": True, "region": "", "reverse_charge": False, "owed": "0.00", "points": "0",
                                  "credit_limit": None}]
    assert [p["customer_group"] for p in data["price_lists"]] == ["trade"]
