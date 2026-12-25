from app.core.ids import new_id
from tests.pos_helpers import API, enrol, product, sale, submit


def test_sale_fields_and_quick_keys_reach_the_till_and_stay_on_the_sale(signup, app):
    owner = signup()
    assert owner.put(f"{API}/settings/pos.sale_fields", json={"value": ["Table"]}).status_code == 200
    item = product(owner, quick_key=True, track_stock=False)
    till = enrol(owner, app)
    data = till.get(f"{API}/pos/bootstrap").json()
    assert data["sale_fields"] == ["Table"] and data["products"][0]["quick_key"] is True
    body = sale(till, owner, item, fields={"Table": "12"})
    assert submit(till, body).status_code == 200
    assert owner.get(f"{API}/sales/{body['id']}").json()["fields"] == {"Table": "12"}
    r = owner.post(f"{API}/sales/{body['id']}/reprint")
    assert "Table: 12" in r.json()["text"]


def test_a_cancelled_basket_is_logged_once(signup, member, app):
    owner = signup()
    item = product(owner)
    till = enrol(owner, app)
    body = {"id": str(new_id()), "cashier_id": owner.user["id"], "cancelled_at": "2026-01-01T10:00:00Z",
            "reason": "Customer changed their mind", "total": "100.00",
            "lines": [{"name": item["name"], "quantity": "1"}]}
    assert till.post(f"{API}/pos/cancellations", json=body).status_code == 200
    assert till.post(f"{API}/pos/cancellations", json=body).status_code == 200
    rows = owner.get(f"{API}/cancellations").json()
    assert [(r["reason"], r["cashier"], r["total"]) for r in rows] == [
        ("Customer changed their mind", "Olive Owner", "100.00")]
    assert till.post(f"{API}/pos/cancellations", json={**body, "id": str(new_id()), "reason": " "}).status_code == 422
    assert member(owner, "w@a.com", "Kitchen Staff").get(f"{API}/cancellations").status_code == 403
    assert signup("o@b.com").get(f"{API}/cancellations").json() == []
