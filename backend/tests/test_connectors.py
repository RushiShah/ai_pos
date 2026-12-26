"""Simulated connections to delivery apps, online stores, couriers, accounting and payroll services."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.core.ids import new_id
from tests.pos_helpers import API, enrol, sale, set_till_pin, submit
from tests.test_omnichannel import get, order_body, post, setup


def connect(owner, kind, **extra):
    return post(owner, "/connections", {"kind": kind, "name": f"Test {kind}", **extra}, 201)


def run(owner, connection, action, status=200, **body):
    return post(owner, f"/connections/{connection['id']}/{action}", body, status)


def orders(owner):
    return get(owner, "/orders")


@pytest.mark.parametrize("kind, fulfilment", [("delivery", "delivery"), ("store", "ship")])
def test_an_order_arrives_from_the_app_and_its_progress_is_sent_back(signup, app, kind, fulfilment):
    owner, _, _, _ = setup(signup, app)
    link = connect(owner, kind)
    first = run(owner, link, "receive")
    assert first["status"] == "done", first
    [order] = orders(owner)
    assert order["channel"] == f"Test {kind}" and order["fulfilment"] == fulfilment and order["payment"] == "paid"
    run(owner, link, "receive")
    assert len(orders(owner)) == 2  # each call brings the next order
    post(owner, f"/orders/{order['id']}/status", {"status": "picking"})
    sent = [r for r in get(owner, f"/connections/{link['id']}/runs") if r["action"] == "status"]
    assert [(r["status"], r["summary"]) for r in sent] == [("done", f"{order['number']} is picking")]


def test_a_service_that_is_down_is_reported_and_can_be_tried_again(signup, app):
    owner, _, _, _ = setup(signup, app)
    link = connect(owner, "delivery")
    post(owner, f"/connections/{link['id']}", {"behaves": "down"})
    failed = run(owner, link, "receive")
    assert failed["status"] == "failed" and "not answering" in failed["error"] and orders(owner) == []
    assert "not answering" in get(owner, "/connections")[0]["last_error"]
    post(owner, f"/connections/{link['id']}", {"behaves": "ok"})
    again = post(owner, f"/connections/runs/{failed['id']}/retry")
    assert again["status"] == "done" and len(orders(owner)) == 1
    post(owner, f"/connections/runs/{failed['id']}/retry", status=409)  # already dealt with
    assert get(owner, "/connections")[0]["last_error"] == ""


def test_an_order_still_moves_when_the_app_cannot_be_told(signup, app):
    owner, _, _, _ = setup(signup, app)
    link = connect(owner, "delivery")
    run(owner, link, "receive")
    post(owner, f"/connections/{link['id']}", {"behaves": "down"})
    [order] = orders(owner)
    assert post(owner, f"/orders/{order['id']}/status", {"status": "picking"})["status"] == "picking"
    assert get(owner, f"/connections/{link['id']}/runs")[0]["status"] == "failed"


def test_a_store_is_sent_prices_and_stock(signup, app):
    owner, _, _, _ = setup(signup, app)
    done = run(owner, connect(owner, "store"), "publish")
    assert done["status"] == "done"
    assert done["detail"]["items"] == [{"sku": "LAMP", "name": "Lamp", "price": "1000.00", "available": "10"}]


def test_a_courier_is_booked_and_tracking_moves_the_order(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    courier = connect(owner, "courier")
    order = post(owner, "/orders", order_body(channel, lamp, fulfilment="ship", address="1 Road", paid=True), 201)
    booked = run(owner, courier, "book", order_id=order["id"])
    assert booked["status"] == "done" and "1 Road" in booked["detail"]["label"]
    tracking = booked["detail"]["tracking"]
    [shown] = orders(owner)
    assert shown["carrier"] == "Test courier" and shown["tracking"] == tracking
    run(owner, courier, "book", 409, order_id=order["id"])  # one parcel, one booking
    run(owner, courier, "track", 409, order_id=order["id"])  # not packed yet
    for step in ("picking", "ready"):
        post(owner, f"/orders/{order['id']}/status", {"status": step})
    run(owner, courier, "track", order_id=order["id"])
    assert orders(owner)[0]["status"] == "shipped" and orders(owner)[0]["sale_number"]
    run(owner, courier, "track", order_id=order["id"])
    assert orders(owner)[0]["status"] == "delivered"


def test_each_journal_entry_reaches_the_accounts_once_under_their_names(signup, app):
    owner, till, lamp, _ = setup(signup, app)
    assert submit(till, sale(till, owner, lamp)).status_code == 200
    today = datetime.now(timezone.utc).date()
    period = {"start": str(today - timedelta(days=2)), "end": str(today + timedelta(days=2))}
    link = connect(owner, "accounting", accounts={"4000 Sales": "4000 Turnover"})
    first = run(owner, link, "send", **period)
    assert first["status"] == "done" and first["detail"]["entries"] >= 1
    assert "4000 Turnover" in {line["account"] for line in first["detail"]["lines"]}
    assert run(owner, link, "send", **period)["detail"]["entries"] == 0  # nothing new, nothing doubled
    assert submit(till, sale(till, owner, lamp)).status_code == 200
    assert run(owner, link, "send", **period)["detail"]["entries"] >= 1


def test_payroll_returns_payslips_and_refuses_to_pay_a_day_twice(signup, app):
    owner, till, _, _ = setup(signup, app)
    me = owner.user["id"]
    assert owner.put(f"{API}/employees/{me}", json={"hourly_rate": "100"}).status_code == 200
    for kind, hour in (("in", 6), ("out", 8)):
        r = till.post(f"{API}/pos/attendance", json={"id": str(new_id()), "user_id": me, "kind": kind,
                                                     "at": datetime(2026, 3, 2, hour, tzinfo=timezone.utc).isoformat()})
        assert r.status_code == 200, r.text
    link = connect(owner, "payroll")
    done = run(owner, link, "send", start="2026-03-01", end="2026-03-31")
    [slip] = done["detail"]["payslips"]
    assert slip["hours"] == "2.00" and slip["gross"] == "200.00"
    assert "not a statutory" in done["detail"]["note"]
    run(owner, link, "send", 409, start="2026-03-31", end="2026-04-30")


def test_only_the_right_people_may_connect_or_run(signup, app, member):
    owner, _, _, _ = setup(signup, app)
    link = connect(owner, "payroll")
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/connections").status_code == 403
    assert cashier.post(f"{API}/connections", json={"kind": "store", "name": "x"}).status_code == 403
    run(cashier, link, "send", 403, start="2026-03-01", end="2026-03-31")
    other = signup("other@a.com")
    assert get(other, "/connections") == []
    run(other, link, "send", 404, start="2026-03-01", end="2026-03-31")


def test_nothing_is_pretended_in_production(signup, app, monkeypatch):
    owner, _, _, _ = setup(signup, app)
    link = connect(owner, "delivery")
    monkeypatch.setattr("app.connectors.mock.settings", replace(settings, app_env="production"))
    failed = run(owner, link, "receive")
    assert failed["status"] == "failed" and "No connection" in failed["error"] and orders(owner) == []
