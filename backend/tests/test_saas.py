from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import session_scope
from app.platform import cli
from app.subscriptions import service as subscriptions
from tests.conftest import PASSWORD
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit

ADMIN_PASSWORD = "operator long password 1"


def post(c, path, body=None, status=200):
    r = c.post(f"{API}{path}", json=body or {})
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def get(c, path, status=200):
    r = c.get(f"{API}{path}")
    assert r.status_code == status, r.text
    return r.json()


def later(monkeypatch, days):
    monkeypatch.setattr(subscriptions, "today", lambda: date.today() + timedelta(days=days))


def branch(owner, code):
    entity = get(owner, "/legal-entities")[0]["id"]
    return owner.post(f"{API}/branches", json={"legal_entity_id": entity, "name": code, "code": code})


def test_a_new_business_is_on_a_trial_and_can_pick_a_plan(signup):
    owner = signup()
    now = get(owner, "/subscription")
    assert now["status"] == "trialing" and now["plan"] == "business" and now["usage"]["branches"] == 1
    assert [p["key"] for p in get(owner, "/plans")] == ["starter", "growth", "business"]
    post(owner, "/subscription/change", {"plan": "growth", "cycle": "monthly", "payment_reference": "decline"}, 402)
    assert get(owner, "/subscription")["status"] == "trialing"
    changed = post(owner, "/subscription/change", {"plan": "growth", "cycle": "annual", "payment_reference": "tok"})
    assert changed["status"] == "active" and changed["plan"] == "growth"
    [invoice] = get(owner, "/subscription/invoices")
    assert invoice["status"] == "paid" and invoice["amount"] == changed["price"]


def test_a_plan_limits_what_can_be_added_but_not_downgraded_below_use(signup, member):
    owner = signup()
    post(owner, "/subscription/change", {"plan": "starter", "cycle": "monthly", "payment_reference": "tok"})
    refused = branch(owner, "TWO")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "plan_limit"
    post(owner, "/modules/restaurant/activate")
    assert post(owner, "/modules/salon/activate", status=409)["error"]["code"] == "plan_limit"
    post(owner, "/subscription/change", {"plan": "growth", "cycle": "monthly", "payment_reference": "tok"})
    assert branch(owner, "TWO").status_code == 201
    assert post(owner, "/subscription/change", {"plan": "starter", "cycle": "monthly", "payment_reference": "tok"},
                409)["error"]["code"] == "over_plan"
    assert member(owner, "c@a.com").get(f"{API}/subscription").status_code == 403


def test_a_lapsed_business_can_still_sell_but_not_grow(signup, app, monkeypatch):
    owner = signup()
    set_till_pin(owner)
    till = enrol(owner, app)
    item = product(owner)
    later(monkeypatch, 16)
    assert get(owner, "/subscription")["status"] == "grace" and branch(owner, "A").status_code == 201
    later(monkeypatch, 30)
    assert get(owner, "/subscription")["status"] == "lapsed"
    assert branch(owner, "B").json()["error"]["code"] == "subscription_lapsed"
    assert owner.post(f"{API}/ai/ask", json={"question": "sales today"}).status_code == 402
    assert submit(till, sale(till, owner, item)).status_code == 200


def test_renewal_charges_and_a_failure_starts_the_grace_period(signup, monkeypatch):
    owner = signup()
    post(owner, "/subscription/change", {"plan": "starter", "cycle": "monthly", "payment_reference": "tok"})
    assert subscriptions.renew(owner.tenant["id"]) == 0  # not due yet
    later(monkeypatch, 32)
    assert subscriptions.renew(owner.tenant["id"]) == 1
    assert len(get(owner, "/subscription/invoices")) == 2 and get(owner, "/subscription")["status"] == "active"
    post(owner, "/subscription/payment-method", {"payment_reference": "decline"})
    later(monkeypatch, 64)
    subscriptions.renew(owner.tenant["id"])
    assert get(owner, "/subscription")["status"] == "past_due"
    assert any(n["kind"] == "billing" for n in get(owner, "/notifications"))
    post(owner, "/subscription/cancel")
    later(monkeypatch, 90)
    assert get(owner, "/subscription")["status"] == "lapsed"


def operator(app, email="ops@platform.example"):
    cli.create_admin(email, ADMIN_PASSWORD)
    c = TestClient(app)
    r = c.post(f"{API}/platform/login", json={"email": email, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def test_the_operator_manages_businesses_without_seeing_inside_them(signup, app):
    owner = signup()
    admin = operator(app)
    assert owner.get(f"{API}/platform/tenants").status_code == 401
    [row] = get(admin, "/platform/tenants")
    assert row["name"] == "Acme" and row["status"] == "active" and row["usage"]["users"] == 1
    path = f"/platform/tenants/{row['id']}"
    assert get(admin, f"{path}/support-view", 403)["error"]["code"] == "no_support_access"
    post(owner, "/support-access", {"hours": 100, "reason": "help"}, 422)
    post(owner, "/support-access", {"hours": 2, "reason": "Till will not sync"}, 201)
    assert get(admin, f"{path}/support-view")["sales_30_days"] == 0
    assert any(e["action"] == "support.view" for e in get(owner, "/audit")["items"])
    owner.delete(f"{API}/support-access")
    get(admin, f"{path}/support-view", 403)
    post(admin, f"{path}/status", {"status": "suspended"})
    assert owner.get(f"{API}/auth/me").status_code in (401, 403)
    post(admin, f"{path}/status", {"status": "active"})
    assert [e["action"] for e in get(admin, "/platform/audit")][:2] == ["tenant.active", "tenant.suspended"]


def test_the_operator_sets_plans_flags_and_sees_health(signup, app):
    owner = signup()
    admin = operator(app)
    put = admin.put(f"{API}/platform/plans/starter", json={"monthly": "25", "annual": "250", "limits": {"branches": 2}})
    assert put.status_code == 200, put.text
    [starter, *_] = get(owner, "/plans")
    assert starter["monthly"] == "25.00" and starter["limits"]["branches"] == 2 and starter["limits"]["users"] == 5
    assert admin.put(f"{API}/platform/flags/ai", json={"enabled": False}).status_code == 200
    assert owner.post(f"{API}/ai/ask", json={"question": "sales today"}).json()["error"]["code"] == "feature_off"
    health = get(admin, "/platform/health")
    assert health["database"] == health["redis"] == "ok" and health["businesses"] == 1
    wrong = TestClient(app).post(f"{API}/platform/login", json={"email": "ops@platform.example", "password": "no" * 8})
    assert wrong.status_code == 401


def test_the_operator_searches_and_pages_the_business_list(signup, app):
    for name in ("Cedar Cafe", "Acacia Books", "Baobab_Hardware"):
        signup(f"owner@{name[:3].lower()}.com", business_name=name)
    admin = operator(app)
    names = lambda query="": [row["name"] for row in get(admin, f"/platform/tenants{query}")]  # noqa: E731
    assert names() == ["Acacia Books", "Baobab_Hardware", "Cedar Cafe"]
    assert names("?limit=2") == ["Acacia Books", "Baobab_Hardware"]
    assert names("?limit=2&offset=2") == ["Cedar Cafe"]
    assert names("?search=CAFE") == ["Cedar Cafe"]
    assert names("?search=_") == ["Baobab_Hardware"]  # a search is text, not a pattern
    with session_scope() as db:  # the list is the operator's; a query with no business set still sees none
        assert db.scalar(text("SELECT count(*) FROM tenants")) == 0
