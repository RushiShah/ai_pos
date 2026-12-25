import base64

from app.core.ids import new_id
from app.tax.engine import for_buyer
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit
from tests.test_staff import period

SPLIT = [{"name": "CGST", "rate": "9", "compound": False}, {"name": "SGST", "rate": "9", "compound": False}]


def shop(signup, app, **overrides):
    owner = signup(**overrides)
    set_till_pin(owner)
    return owner, enrol(owner, app)


def put(owner, key, value, status=200):
    r = owner.put(f"{API}/settings/{key}", json={"value": value})
    assert r.status_code == status, r.text


def test_tax_follows_who_is_buying_and_where_they_are():
    assert for_buyer(SPLIT, exempt=False, reverse_charge=False, home="KA", region="KA") == SPLIT
    assert for_buyer(SPLIT, exempt=False, reverse_charge=False, home="KA", region="") == SPLIT
    assert for_buyer(SPLIT, exempt=False, reverse_charge=False, home="KA", region="MH") == [
        {"name": "IGST", "rate": "18", "compound": False}]
    assert for_buyer(SPLIT, exempt=True, reverse_charge=False, home="KA", region="KA") == []
    assert for_buyer(SPLIT, exempt=False, reverse_charge=True, home="KA", region="MH") == []


def test_the_server_expects_igst_for_a_buyer_in_another_state_and_no_tax_under_reverse_charge(signup, app):
    owner, till = shop(signup, app)
    category = owner.post(f"{API}/tax-categories", json={
        "name": "GST 18", "effective_from": "2026-01-01", "components": SPLIT}).json()
    item = product(owner, "Fan", tax_category_id=category["id"], track_stock=False)
    put(owner, "tax.region", "KA")
    away = owner.post(f"{API}/customers", json={"name": "Away", "region": "MH"}).json()
    reverse = owner.post(f"{API}/customers", json={"name": "Trader", "reverse_charge": True}).json()

    def flags(customer, components):
        buyer = {"id": customer["id"], "name": customer["name"], "phone": ""}
        body = sale(till, owner, item, components=components, customer=buyer)
        return submit(till, body).json()["flags"]

    assert flags(away, [{"name": "IGST", "rate": "18", "compound": False}]) == []
    assert flags(away, SPLIT) == ["tax_differs"]
    assert flags(reverse, []) == []


def test_document_numbers_use_the_business_prefixes(signup, app):
    owner, till = shop(signup, app)
    put(owner, "numbering.invoice_prefix", "AC-INV")
    put(owner, "numbering.invoice_prefix", "has space", 422)
    put(owner, "sales.invoices_enabled", True)
    put(owner, "numbering.receipt_prefix", "AC")
    assert till.get(f"{API}/pos/bootstrap").json()["receipt_prefix"] == "AC"
    body = sale(till, owner, product(owner, track_stock=False))
    assert submit(till, body).status_code == 200
    r = owner.post(f"{API}/sales/{body['id']}/invoice", json={"name": "Buyer"})
    assert r.json()["number"] == "AC-INV-000001", r.text


def test_commission_starts_once_the_month_target_is_reached(signup, app):
    owner, till = shop(signup, app)
    item = product(owner, track_stock=False)  # 100
    r = owner.post(f"{API}/commission-rules", json={"name": "Above 150", "percent": "10", "monthly_target": "150"})
    assert r.status_code == 201, r.text
    for _ in range(3):
        assert submit(till, sale(till, owner, item)).status_code == 200
    [row] = owner.get(f"{API}/performance", params=period()).json()
    assert row["commission"] == "15.00"  # nothing on the first 100, then half of the second and all of the third


def test_files_can_be_attached_to_a_product(signup, member):
    owner = signup()
    item = product(owner)
    data = base64.b64encode(b"%PDF-1.4 manual").decode()
    path = f"{API}/products/{item['id']}/attachments"
    r = owner.post(path, json={"name": "manual.pdf", "data_url": f"data:application/pdf;base64,{data}"})
    assert r.status_code == 201, r.text
    assert owner.post(path, json={"name": "a.exe", "data_url": f"data:application/x-msdownload;base64,{data}"}
                      ).status_code == 422
    [row] = owner.get(path).json()
    assert (row["name"], row["size"]) == ("manual.pdf", 15)
    got = owner.get(f"{path}/{row['id']}")
    assert got.content == b"%PDF-1.4 manual" and "attachment" in got.headers["content-disposition"]
    assert member(owner, "c@a.com").delete(f"{path}/{row['id']}").status_code == 403
    assert owner.delete(f"{path}/{row['id']}").status_code == 204
    assert owner.get(path).json() == []


def test_one_customers_data_can_be_exported_and_erased(signup, app, member):
    owner, till = shop(signup, app)
    c = owner.post(f"{API}/customers", json={"name": "Asha", "phone": "0700000001", "email": "asha@x.com"}).json()
    owner.post(f"{API}/customers/{c['id']}/notes", json={"text": "Likes tea", "kind": "note"})
    body = sale(till, owner, product(owner, track_stock=False),
                customer={"id": c["id"], "name": "Asha", "phone": "0700000001"})
    assert submit(till, body).status_code == 200
    data = owner.get(f"{API}/customers/{c['id']}/data").json()
    assert data["customer"]["email"] == "asha@x.com" and len(data["sales"]) == 1 and len(data["notes"]) == 1
    path = f"{API}/customers/{c['id']}/erase"
    assert member(owner, "c@a.com").post(path, json={"confirm": "Asha"}).status_code == 403
    assert owner.post(path, json={"confirm": "asha?"}).status_code == 422
    assert owner.post(path, json={"confirm": "Asha"}).status_code == 204
    after = owner.get(f"{API}/customers/{c['id']}/data").json()
    assert after["customer"]["name"] == "Erased customer" and after["customer"]["phone"] is None
    assert after["notes"] == [] and len(after["sales"]) == 1  # the sale stays, it is a financial record
    assert "asha" not in str(after).lower()


def test_customers_and_suppliers_import_and_export_as_csv(signup):
    owner = signup()
    for kind in ("customers", "suppliers"):
        path = f"{API}/{kind}"
        r = owner.post(f"{path}/import", json={"csv": "name,phone,email\nAsha,0700000001,a@x.com\n=Bo,,\n"})
        assert r.status_code == 200 and r.json() == {"created": 2, "updated": 0}, r.text
        r = owner.post(f"{path}/import", json={"csv": "name,phone,email\nAsha,0700000001,new@x.com\n"})
        assert r.json() == {"created": 0, "updated": 1}, r.text
        bad = owner.post(f"{path}/import", json={"csv": "name\nCy\n\n,\n" if False else "name,phone\nCy,1\n,2\n"})
        assert bad.status_code == 422 and bad.json()["error"]["details"]["errors"][0]["row"] == 3
        out = owner.get(f"{path}/export").text
        assert "new@x.com" in out and "'=Bo" in out and "Cy" not in out
