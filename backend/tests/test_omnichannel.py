"""Online orders, the public API and webhooks, and notifications."""
import hashlib
import hmac
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.integrations import webhooks
from app.notify import service as notify
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit


def post(c, path, body=None, status=200):
    r = c.post(f"{API}{path}", json=body or {})
    assert r.status_code == status, r.text
    return r.json()


def get(c, path, **params):
    r = c.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def setup(signup, app, stock="10"):
    owner = signup()
    set_till_pin(owner)
    till = enrol(owner, app)
    lamp = product(owner, "Lamp", "1000", sku="LAMP", track_stock=True)
    warehouse = owner.get(f"{API}/warehouses").json()[0]["id"]
    if stock != "0":
        post(owner, "/stock/movements", {"product_id": lamp["id"], "warehouse_id": warehouse, "kind": "receive",
                                         "quantity": stock, "reason": "Delivery"}, 201)
    channel = post(owner, "/channels", {"name": "Web shop", "kind": "online"}, 201)
    return owner, till, lamp, channel


def order_body(channel, lamp, **extra):
    return {"channel_id": channel["id"], "fulfilment": "collect", "lines": [{"sku": "LAMP", "quantity": "2"}],
            "customer": {"name": "Wanjiru", "phone": "0711000000", "email": "w@example.com"}, **extra}


def on_hand(owner, lamp):
    [level] = [x for x in get(owner, "/stock/levels") if x["product_id"] == lamp["id"]]
    return level


def test_a_prepaid_order_is_picked_shipped_and_becomes_a_sale(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    order = post(owner, "/orders", order_body(channel, lamp, fulfilment="ship", address="1 Road", paid=True), 201)
    assert order["status"] == "placed" and order["total"] == "2000.00" and order["payment"] == "paid"
    assert on_hand(owner, lamp)["available"] == "8"  # held for this order
    path = f"/orders/{order['id']}"
    post(owner, f"{path}/status", {"status": "shipped"}, 409)  # not picked yet
    for step in ("picking", "ready"):
        post(owner, f"{path}/status", {"status": step})
    shipped = post(owner, f"{path}/status", {"status": "shipped", "carrier": "Mock Courier", "tracking": "MC-1"})
    assert shipped["tracking"] == "MC-1" and shipped["sale_number"]
    [sold] = get(owner, "/sales")
    assert sold["total"] == "2000.00" or sold["total"] == "2000.0000"
    assert sold["flags"] == [] and sold["balance"] == "0.00"
    assert on_hand(owner, lamp)["on_hand"] == "8"
    assert post(owner, f"{path}/status", {"status": "delivered"})["status"] == "delivered"
    assert any("shipped" in m["body"] for m in get(owner, "/dev/outbox") if m["to"] == "0711000000")


def test_click_and_collect_unpaid_is_taken_at_the_till(signup, app):
    owner, till, lamp, channel = setup(signup, app)
    order = post(owner, "/orders", order_body(channel, lamp), 201)
    path = f"/orders/{order['id']}"
    for step in ("picking", "ready"):
        post(owner, f"{path}/status", {"status": step})
    post(owner, f"{path}/status", {"status": "collected"}, 409)  # not paid
    [doc] = till.get(f"{API}/pos/documents").json()
    assert submit(till, sale(till, owner, lamp, quantity="2", document_id=doc["id"])).json()["flags"] == []
    assert post(owner, f"{path}/status", {"status": "collected"})["status"] == "collected"


def test_cancelling_a_paid_order_refunds_and_releases_the_stock(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    order = post(owner, "/orders", order_body(channel, lamp, paid=True), 201)
    cancelled = post(owner, f"/orders/{order['id']}/status", {"status": "cancelled", "reason": "Changed mind"})
    assert cancelled["payment"] == "refunded" and on_hand(owner, lamp)["available"] == "10"


def test_a_channel_has_its_own_prices_and_a_resent_order_is_not_doubled(signup, app):
    owner, _, lamp, _ = setup(signup, app)
    listed = post(owner, "/price-lists", {"name": "Web", "customer_group": "web"}, 201)
    owner.put(f"{API}/price-lists/{listed['id']}/prices",
              json=[{"product_id": lamp["id"], "price": "900", "min_quantity": "1"}])
    web = post(owner, "/channels", {"name": "Market", "kind": "marketplace", "price_group": "web"}, 201)
    body = order_body(web, lamp, external_id="M-55")
    first = post(owner, "/orders", body, 201)
    assert first["total"] == "1800.00"
    assert post(owner, "/orders", body, 201)["id"] == first["id"]
    post(owner, "/orders", {**body, "lines": [{"sku": "LAMP", "quantity": "1"}]}, 409)


def test_the_branch_with_stock_gets_the_order(signup, app):
    owner, _, lamp, channel = setup(signup, app, stock="0")
    entity = owner.get(f"{API}/legal-entities").json()[0]["id"]
    second = post(owner, "/branches", {"legal_entity_id": entity, "name": "Depot", "code": "DEP",
                                       "timezone": "Africa/Nairobi"}, 201)
    store = post(owner, "/warehouses", {"branch_id": second["id"], "name": "Depot store"}, 201)
    post(owner, "/stock/movements", {"product_id": lamp["id"], "warehouse_id": store["id"], "kind": "receive",
                                     "quantity": "5", "reason": "Delivery"}, 201)
    order = post(owner, "/orders", order_body(channel, lamp), 201)
    assert order["branch_id"] == second["id"] and not order["short"]


# --- public API and webhooks ---

def api_client(app, owner, scopes, sandbox=False):
    made = post(owner, "/api-keys", {"name": "Shop", "scopes": scopes, "sandbox": sandbox}, 201)
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['key']}"
    return c, made


def test_an_api_key_is_scoped_and_can_be_revoked(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    reader, made = api_client(app, owner, ["catalog:read"])
    [item] = get(reader, "/public/products")
    assert (item["sku"], item["price"], item["available"]) == ("LAMP", "1000.00", "10")
    assert reader.post(f"{API}/public/orders", json=order_body(channel, lamp)).status_code == 403
    assert made["key"] not in json.dumps(get(owner, "/api-keys"))  # shown once only
    assert TestClient(app).get(f"{API}/public/products").status_code == 401
    post(owner, f"/api-keys/{made['id']}/revoke")
    assert reader.get(f"{API}/public/products").status_code == 401
    assert get(owner, "/api-keys")[0]["calls"] == 2


def test_orders_arrive_through_the_api_and_sandbox_orders_touch_nothing(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    live, _ = api_client(app, owner, ["orders:write"])
    body = order_body(channel, lamp, paid=True, external_id="W-1")
    order = post(live, "/public/orders", body, 201)
    assert get(live, f"/public/orders/{order['id']}")["status"] == "placed"
    follower, _ = api_client(app, owner, ["orders:read"])  # may follow orders, not place them
    assert get(follower, f"/public/orders/{order['id']}")["status"] == "placed"
    assert follower.post(f"{API}/public/orders", json=body).status_code == 403
    test, _ = api_client(app, owner, ["orders:write"], sandbox=True)
    trial = post(test, "/public/orders", {**body, "external_id": "W-2"}, 201)
    assert trial["test"] and on_hand(owner, lamp)["available"] == "8"
    post(owner, f"/orders/{trial['id']}/status", {"status": "picking"}, 409)


def test_webhooks_are_signed_retried_and_cannot_reach_inside_the_network(signup, app, monkeypatch):
    owner, till, lamp, _ = setup(signup, app)
    hook = post(owner, "/webhooks", {"url": "https://example.com/hook", "events": ["sale.completed"]}, 201)
    sent, replies = [], [500, 200]

    def deliver(url, body, headers):
        sent.append((url, body, headers))
        return replies.pop(0)

    monkeypatch.setattr(webhooks, "transport", deliver)
    assert submit(till, sale(till, owner, lamp)).status_code == 200
    webhooks.run(owner.tenant["id"])
    [first] = get(owner, "/webhooks/deliveries")
    assert first["status"] == "retrying" and first["attempts"] == 1
    post(owner, f"/webhooks/deliveries/{first['id']}/retry")
    webhooks.run(owner.tenant["id"])
    assert get(owner, "/webhooks/deliveries")[0]["status"] == "delivered"
    url, body, headers = sent[-1]
    stamp, mac = (part.split("=")[1] for part in headers["X-Signature"].split(","))
    assert hmac.new(hook["secret"].encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest() == mac
    assert json.loads(body)["event"] == "sale.completed"

    for url in ("http://127.0.0.1:8000/", "http://169.254.169.254/latest", "http://[::1]/", "ftp://example.com/"):
        with pytest.raises(ValueError):
            webhooks.check_address(url)


# --- notifications ---

def test_people_are_told_what_needs_them_and_can_turn_it_off(signup, app, member):
    owner, _, lamp, channel = setup(signup, app, stock="3")
    cashier = member(owner, "c@a.com")
    clerk = member(owner, "s@a.com", role="Store Manager")
    post(owner, "/orders", order_body(channel, lamp), 201)
    [note] = get(clerk, "/notifications")
    assert note["kind"] == "order" and not note["read"] and "Web shop" in note["body"]
    post(clerk, f"/notifications/{note['id']}/read")
    assert get(clerk, "/notifications/unread") == {"count": 0}
    clerk.put(f"{API}/notifications/preferences", json={"order": {"app": False, "email": True}})
    post(owner, "/orders", order_body(channel, lamp, lines=[{"sku": "LAMP", "quantity": "1"}]), 201)
    assert len(get(clerk, "/notifications")) == 1
    assert any(m["to"] == "s@a.com" for m in get(owner, "/dev/outbox"))
    assert get(cashier, "/notifications")  # cashiers hear about orders too


def test_low_stock_is_raised_once_a_week(signup, app):
    owner, _, lamp, _ = setup(signup, app, stock="1")
    warehouse = owner.get(f"{API}/warehouses").json()[0]["id"]
    owner.put(f"{API}/stock/reorder", json={"product_id": lamp["id"], "warehouse_id": warehouse,
                                             "reorder_point": "5", "reorder_quantity": "10", "safety_stock": "0"})
    jobs.run()
    jobs.run()
    assert [n["kind"] for n in get(owner, "/notifications")] == ["stock"]


def test_message_wording_can_be_changed_and_failures_are_retried(signup, app, monkeypatch):
    owner, _, lamp, channel = setup(signup, app)
    owner.put(f"{API}/message-templates/order.placed", json={"subject": "Asante", "body": "Oda {number} imepokelewa"})
    owner.put(f"{API}/message-templates/order.ready", json={"subject": "x", "body": "{nonsense}"}).status_code == 422

    class Broken:
        def send(self, *a):
            raise OSError("no network")

    from app.providers import registry

    working = registry.sms
    monkeypatch.setattr(registry, "sms", lambda: Broken())
    order = post(owner, "/orders", order_body(channel, lamp), 201)
    failed = [m for m in get(owner, "/messages") if m["channel"] == "sms"]
    assert failed[0]["status"] == "failed" and "no network" in failed[0]["error"]
    monkeypatch.setattr(registry, "sms", working)
    jobs.run()
    [done] = [m for m in get(owner, "/messages") if m["channel"] == "sms"]
    assert done["status"] == "sent" and done["attempts"] == 2
    assert done["body"] == f"Oda {order['number']} imepokelewa"
