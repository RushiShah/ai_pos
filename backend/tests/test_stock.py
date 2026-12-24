from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import session_scope
from app.core.errors import AppError
from app.stock import service as stock

API = "/api/v1"


def setup(c, **product):
    p = c.post(f"{API}/products", json={"name": "Cola", "price": "1", **product}).json()["id"]
    w = c.get(f"{API}/warehouses").json()[0]["id"]
    return p, w


def move(c, p, w, kind, quantity, reason="test"):
    return c.post(f"{API}/stock/movements",
                  json={"product_id": p, "warehouse_id": w, "kind": kind, "quantity": quantity, "reason": reason})


def balance(c, p, w):
    rows = c.get(f"{API}/stock/balances", params={"warehouse_id": w}).json()
    return next((r["quantity"] for r in rows if r["product_id"] == p), "0")


def test_balance_is_the_sum_of_movements(signup):
    owner = signup()
    p, w = setup(owner)
    for kind, quantity in [("receive", "10"), ("damage", "1"), ("write_off", "0.5"), ("adjust", "-2"),
                           ("adjust", "0.25")]:
        assert move(owner, p, w, kind, quantity).status_code == 201, kind
    assert balance(owner, p, w) == "6.750"
    listed = owner.get(f"{API}/stock/movements").json()
    assert [m["quantity"] for m in listed] == ["0.250", "-2.000", "-0.500", "-1.000", "10.000"]


@pytest.mark.parametrize("kind,quantity", [("receive", "-1"), ("receive", "0"), ("adjust", "0"),
                                           ("sell", "1"), ("receive", "1.0005")])
def test_impossible_movements_are_refused(signup, kind, quantity):
    owner = signup()
    assert move(owner, *setup(owner), kind, quantity).status_code == 422


def test_stock_cannot_go_below_zero_unless_allowed(signup):
    owner = signup()
    p, w = setup(owner)
    r = move(owner, p, w, "damage", "1")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_enough_stock"
    owner.put(f"{API}/settings/inventory.allow_negative", json={"value": True})
    assert move(owner, p, w, "damage", "1").status_code == 201


def test_two_withdrawals_at_once_cannot_both_win(signup):
    owner = signup()
    p, w = setup(owner)
    move(owner, p, w, "receive", "1")
    tenant, user = UUID(owner.tenant["id"]), UUID(owner.user["id"])

    def take(_):
        try:
            with session_scope(tenant) as db:
                stock.record(db, tenant, user, UUID(p), UUID(w), "damage", Decimal(1), "race")
            return True
        except AppError:
            return False

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(take, range(4))) == 1
    assert balance(owner, p, w) == "0.000"


@pytest.mark.parametrize("sql", ["UPDATE stock_movements SET quantity = 1", "DELETE FROM stock_movements"])
def test_history_cannot_be_rewritten(signup, sql):
    owner = signup()
    p, w = setup(owner)
    move(owner, p, w, "receive", "1")
    with pytest.raises(ProgrammingError, match="permission denied"):
        with session_scope(owner.tenant["id"]) as db:
            db.execute(text(sql))


def test_services_and_parents_of_variants_hold_no_stock(signup):
    owner = signup()
    service, w = setup(owner, type="service")
    assert move(owner, service, w, "receive", "1").status_code == 422
    parent, _ = setup(owner, name="Shirt")
    setup(owner, name="Shirt S", parent_id=parent)
    assert move(owner, parent, w, "receive", "1").status_code == 422


def test_scope_and_business_boundaries(signup, member, org):
    owner, other = signup(), signup("owner@b.com")
    o = org(owner)
    p, _ = setup(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    assert move(manager, p, o["w1"], "receive", "5").status_code == 201
    assert move(manager, p, o["w2"], "receive", "5").status_code == 404
    move(owner, p, o["w2"], "receive", "7")
    assert {r["warehouse_id"] for r in manager.get(f"{API}/stock/balances").json()} == {o["w1"]}
    assert {r["warehouse_id"] for r in manager.get(f"{API}/stock/movements").json()} == {o["w1"]}
    assert move(other, p, o["w1"], "receive", "1").status_code == 404
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/stock/balances").status_code == 403


def test_new_business_has_a_warehouse(signup):
    assert [w["name"] for w in signup().get(f"{API}/warehouses").json()] == ["Main store"]
