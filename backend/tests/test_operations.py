from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.core.db import session_scope
from app.integrations import webhooks
from app.platform.models import Flag  # noqa: F401  (tables the console uses)
from app.subscriptions import service as subscriptions
from app.subscriptions.models import PlanOverride
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit
from tests.test_omnichannel import api_client, order_body, setup
from tests.test_restaurant import get, post
from tests.test_saas import operator


def test_people_are_warned_before_a_limit_is_reached_and_before_the_trial_ends(signup, monkeypatch):
    owner = signup()
    tenant = owner.tenant["id"]
    notes = lambda: [n["title"] for n in get(owner, "/notifications")]  # noqa: E731
    subscriptions.warn(tenant)
    assert notes() == []
    with session_scope() as db:
        db.add(PlanOverride(key="business", data={"limits": {"users": 1}}))
    subscriptions.warn(tenant)
    subscriptions.warn(tenant)  # once, not every time the jobs run
    assert notes() == ["You have used 1 of 1 users"]
    monkeypatch.setattr(subscriptions, "today", lambda: date.today() + timedelta(days=12))
    jobs.run()
    assert "Your trial ends soon" in notes()


def test_a_business_asks_for_help_and_the_operator_answers(signup, app):
    owner, other = signup(), signup("b@b.com")
    admin = operator(app)
    ticket = post(owner, "/support/tickets", {"subject": "Printer", "message": "It will not print"}, 201)
    [waiting] = get(admin, "/platform/tickets")
    assert waiting["subject"] == "Printer" and waiting["business"] == "Acme" and waiting["status"] == "open"
    post(admin, f"/platform/tickets/{waiting['tenant_id']}/{ticket['id']}/reply", {"message": "Check the paper"})
    [seen] = get(owner, "/support/tickets")
    assert seen["status"] == "answered" and [m["from"] for m in seen["messages"]] == ["you", "support"]
    assert get(other, "/support/tickets") == []
    assert other.post(f"{API}/support/tickets/{ticket['id']}/reply", json={"message": "me"}).status_code == 404
    post(owner, f"/support/tickets/{ticket['id']}/reply", {"message": "Thanks, fixed", "close": True})
    assert get(admin, "/platform/tickets") == []  # only what still needs looking at


def test_the_operator_sets_what_every_business_sees(signup, app):
    owner = signup()
    admin = operator(app)
    r = admin.put(f"{API}/platform/settings", json={"support_email": "help@pos.example", "announcement": "Upgrade Sunday"})
    assert r.status_code == 200, r.text
    assert get(owner, "/support/notice") == {"support_email": "help@pos.example", "announcement": "Upgrade Sunday"}
    providers = get(admin, "/platform/settings")["providers"]
    assert providers["payments"] == "simulated" and providers["email"] == "simulated"


def test_a_repeated_api_order_is_not_placed_twice_and_use_is_counted(signup, app):
    owner, _, lamp, channel = setup(signup, app)
    live, made = api_client(app, owner, ["orders:write"])
    body = order_body(channel, lamp)
    key = {"Idempotency-Key": "order-1"}
    first = live.post(f"{API}/public/orders", json=body, headers=key)
    again = live.post(f"{API}/public/orders", json=body, headers=key)
    assert first.status_code == again.status_code == 201 and first.json() == again.json()
    assert len(get(owner, "/orders")) == 1
    other = live.post(f"{API}/public/orders", json=order_body(channel, lamp, note_for="x", fulfilment="ship"),
                      headers=key)
    assert other.status_code == 409 and other.json()["error"]["code"] == "idempotency_mismatch"
    [day] = get(owner, f"/api-keys/{made['id']}/usage")
    assert day == {"day": str(date.today()), "calls": 3}


def test_a_broken_receiver_is_left_alone_and_what_failed_is_listed(signup, app, monkeypatch):
    owner, till, lamp, _ = setup(signup, app)
    post(owner, "/webhooks", {"url": "https://example.com/hook", "events": ["sale.completed"]}, 201)
    calls = []

    def down(url, body, headers):
        calls.append(url)
        return 500

    monkeypatch.setattr(webhooks, "transport", down)
    for _ in range(7):
        assert submit(till, sale(till, owner, lamp)).status_code == 200
    webhooks.run(owner.tenant["id"])
    assert len(calls) == 5  # then the circuit opens and the rest wait
    with session_scope(owner.tenant["id"]) as db:
        from app.integrations.models import Delivery

        for row in db.query(Delivery):
            row.status = "failed"
    dead = get(owner, "/dead-letters")
    assert len(dead) == 7 and dead[0]["kind"] == "webhook"
    post(owner, f"/dead-letters/webhook/{dead[0]['id']}/retry")
    assert len(get(owner, "/dead-letters")) == 6


def test_an_upload_carrying_a_virus_or_a_program_is_refused(signup):
    owner = signup()
    item = product(owner)
    eicar = r"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    import base64

    for content in (eicar.encode(), b"MZ\x90\x00program"):
        r = owner.post(f"{API}/products/{item['id']}/attachments",
                       json={"name": "note.pdf",
                             "data_url": "data:application/pdf;base64," + base64.b64encode(content).decode()})
        assert r.status_code == 422 and r.json()["error"]["code"] == "file_refused", r.text


def test_figures_for_monitoring_need_the_token_and_requests_can_be_traced(app, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "scrape-me")
    client = TestClient(app)
    assert client.get(f"{API}/metrics").status_code == 401
    trace = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    r = client.get(f"{API}/health", headers={"traceparent": trace})
    assert r.headers["traceparent"].split("-")[1] == "0af7651916cd43dd8448eb211c80319c"
    text = client.get(f"{API}/metrics", headers={"Authorization": "Bearer scrape-me"}).text
    assert 'pos_requests_total{method="GET",status="200"}' in text and "pos_request_seconds_sum" in text
    monkeypatch.delenv("METRICS_TOKEN")
    assert client.get(f"{API}/metrics", headers={"Authorization": "Bearer "}).status_code == 401


def test_an_unexpected_failure_is_recorded_for_the_operator(signup, app, monkeypatch):
    from app.localization import router as localization

    owner = signup()
    admin = operator(app)

    def broken(*args, **kwargs):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(localization.access, "allowed_ids", broken)
    quiet = TestClient(app, raise_server_exceptions=False, cookies=owner.cookies)
    r = quiet.get(f"{API}/country-packs")
    assert r.status_code == 500 and "secret detail" not in r.text
    [latest, *_] = get(admin, "/platform/health")["recent_errors"]
    assert latest["type"] == "RuntimeError" and latest["path"].endswith("/country-packs")
    assert "secret detail" not in str(latest)  # messages can carry personal data


def test_files_can_live_in_s3_compatible_storage(monkeypatch):
    from app.providers import storage

    kept = {}

    class Missing(Exception):
        response = {"Error": {"Code": "NoSuchKey"}}

    class Fake:
        def put_object(self, Bucket, Key, Body, ServerSideEncryption):
            kept[Bucket, Key] = Body

        def get_object(self, Bucket, Key):
            import io

            if (Bucket, Key) not in kept:
                raise Missing
            return {"Body": io.BytesIO(kept[Bucket, Key])}

    monkeypatch.setenv("S3_BUCKET", "shop-files")
    monkeypatch.setattr(storage, "_client", lambda: Fake())
    storage.put("t/products/1", b"picture")
    assert storage.get("t/products/1") == b"picture" and ("shop-files", "t/products/1") in kept
    assert storage.get("t/products/2") is None
    with pytest.raises(Exception, match="cannot be accepted"):
        storage.put("t/products/3", b"MZ\x90\x00")
