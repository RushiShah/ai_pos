from fastapi.testclient import TestClient

from app.core.ids import new_id
from tests.conftest import PASSWORD

API = "/api/v1"


def enrol(owner, app, name="Tablet"):
    register = owner.get(f"{API}/registers").json()
    if not register:
        branch = owner.get(f"{API}/branches").json()[0]["id"]
        register = [owner.post(f"{API}/registers", json={"branch_id": branch, "name": "Till", "code": "T1"}).json()]
    r = owner.post(f"{API}/pos/devices", json={"register_id": register[0]["id"], "name": name})
    assert r.status_code == 201, r.text
    till = TestClient(app)
    till.headers["X-Device-Token"] = r.json()["token"]
    till.device = r.json()
    return till


def set_till_pin(user, pin="482913"):
    assert user.put(f"{API}/me/till-pin", json={"pin": pin, "password": PASSWORD}).status_code == 204


def product(c, name="Cola", price="100", **extra):
    r = c.post(f"{API}/products", json={"name": name, "price": price, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def sale(till, cashier, item, quantity="1", price=None, components=(), discount="0", **extra):
    from decimal import Decimal

    from app.tax.engine import calculate

    line = {"product_id": item["id"], "name": item["name"], "sku": item["sku"], "quantity": quantity,
            "unit_price": price or item["price"], "discount": discount, "components": list(components), "choices": []}
    options = {"inclusive": False, "rounding": "half_up", "level": "line", "minor_units": 2, "cash_step": "0"}
    t = calculate([line], inclusive=False, rounding="half_up", level="line", minor_units=2,
                  order_discount=Decimal(extra.get("order_discount", "0")))
    totals = {"net": str(t.net), "taxes": {k: str(v) for k, v in t.taxes.items()}, "total": str(t.total),
              "payable": str(t.payable)}
    from datetime import datetime, timezone

    return {"id": str(new_id()), "number": f"MAIN-T1-1-{new_id().hex[-6:]}", "cashier_id": cashier.user["id"],
            "sold_at": datetime.now(timezone.utc).isoformat(), "currency": "KES", "lines": [line],
            "options": options, "totals": totals, "tendered": totals["payable"], **extra}


def submit(till, body):
    return till.post(f"{API}/pos/sales", json=body)


def pay(method="cash", amount="100.00", **extra):
    return {"id": str(new_id()), "method": method, "amount": amount, **extra}


def methods(owner, *names):
    r = owner.put(f"{API}/settings/payments.methods", json={"value": list(names)})
    assert r.status_code == 200, r.text
