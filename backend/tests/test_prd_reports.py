from datetime import date, timedelta

from sqlalchemy import text

from tests.pos_helpers import API
from tests.test_purchasing import order, receive, shop


def backdate(owner_engine, owner, sql, **values):
    """Change history directly; row security applies to the database owner too."""
    with owner_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": owner.tenant["id"]})
        assert c.execute(text(sql), values).rowcount


def run(client, key):
    r = client.get(f"{API}/reports/{key}", params={"start": "2026-01-01", "end": date.today().isoformat()})
    assert r.status_code == 200, r.text
    return r.json()["rows"]


def test_stock_ageing_counts_what_is_left_from_the_newest_receipts(signup, owner_engine):
    owner, item, warehouse, supplier = shop(signup)
    assert receive(owner, item, warehouse, supplier, "10").status_code == 201
    backdate(owner_engine, owner, "UPDATE stock_movements SET created_at = now() - interval '120 days'")
    assert receive(owner, item, warehouse, supplier, "4").status_code == 201
    [row] = run(owner, "stock_ageing")
    assert row["name"] == "Rice"
    assert (row["d30"], row["d60"], row["d90"], row["older"], row["quantity"]) == ("4", "0", "0", "10", "14")


def test_supplier_performance_shows_lead_time_fill_rate_and_what_is_late(signup, owner_engine):
    owner, item, warehouse, supplier = shop(signup)
    full = order(owner, item, warehouse, supplier)
    owner.post(f"{API}/purchase-orders/{full['id']}/approve", json={})
    receive(owner, item, warehouse, supplier, "10", full["id"])
    late = order(owner, item, warehouse, supplier)
    owner.post(f"{API}/purchase-orders/{late['id']}/approve", json={})
    receive(owner, item, warehouse, supplier, "5", late["id"])
    backdate(owner_engine, owner, "UPDATE purchase_orders SET expected_on = :day", day=date.today() - timedelta(days=1))
    [row] = run(owner, "supplier_performance")
    assert row["name"] == "Grain Co"
    assert (row["orders"], row["fill_percent"], row["overdue"]) == ("2", "75", "1")
    assert (row["lead_days"], row["on_time_percent"]) == ("0", "0")
