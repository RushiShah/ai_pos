from sqlalchemy import select, text

from app.approvals import service as approvals
from app.audit.models import AuditEvent
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.errors import AppError
from tests.conftest import PASSWORD

API = "/api/v1"


def set_pin(user, pin="4321"):
    assert user.put(f"{API}/me/pin", json={"pin": pin, "password": PASSWORD}).status_code == 204


def ask(user, **extra):
    body = {"action": "sale.refund", "permission": "sales.refund", "scope_type": "tenant",
            "payload": {"sale": "S1", "amount": "10.00"}, **extra}
    r = user.post(f"{API}/approvals", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def decide(user, approval, email, pin="4321", decision="approve"):
    return user.post(f"{API}/approvals/{approval}/decide",
                     json={"decision": decision, "approver_email": email, "pin": pin})


def consume(user, approval, payload):
    ctx = Ctx(user.tenant["id"], user.user["id"], None, None)
    try:
        with session_scope(ctx.tenant_id) as db:
            approvals.consume(db, ctx, approval, "sale.refund", payload)
    except AppError as e:
        return e.status
    return 200


def test_manager_pin_approves_once_and_only_for_the_same_payload(signup, member):
    owner = signup()
    set_pin(owner)
    cashier = member(owner, "c@a.com")
    a = ask(cashier)
    assert consume(cashier, a, {"sale": "S1", "amount": "10.00"}) == 409  # not decided yet
    assert decide(cashier, a, "owner@a.com").status_code == 200
    assert consume(cashier, a, {"sale": "S1", "amount": "99.00"}) == 409
    assert consume(cashier, a, {"sale": "S1", "amount": "10.00"}) == 200
    assert consume(cashier, a, {"sale": "S1", "amount": "10.00"}) == 409


def test_requester_cannot_approve_own_request(signup):
    owner = signup()
    set_pin(owner)
    r = decide(owner, ask(owner), "owner@a.com")
    assert r.status_code == 403 and r.json()["error"]["code"] == "self_approval"


def test_approver_needs_the_permission(signup, member):
    owner = signup()
    a_cashier, other = member(owner, "c@a.com"), member(owner, "d@a.com")
    set_pin(other)
    assert decide(a_cashier, ask(a_cashier), "d@a.com").status_code == 403


def test_wrong_pin_locks_after_five_tries(signup, member):
    owner = signup()
    set_pin(owner)
    cashier = member(owner, "c@a.com")
    a = ask(cashier)
    for _ in range(5):
        assert decide(cashier, a, "owner@a.com", "0000").status_code == 403
    assert decide(cashier, a, "owner@a.com").status_code == 429


def test_expired_approval_cannot_be_used(signup, member, owner_engine):
    owner = signup()
    set_pin(owner)
    cashier = member(owner, "c@a.com")
    a = ask(cashier)
    decide(cashier, a, "owner@a.com")
    with owner_engine.begin() as db:
        db.execute(text("ALTER TABLE approvals NO FORCE ROW LEVEL SECURITY"))
        db.execute(text("UPDATE approvals SET expires_at = now() - interval '1 second'"))
        db.execute(text("ALTER TABLE approvals FORCE ROW LEVEL SECURITY"))
    assert consume(cashier, a, {"sale": "S1", "amount": "10.00"}) == 409


def test_elevation_expires_is_audited_and_shows_in_effective_access(signup, member, owner_engine):
    owner = signup()
    cashier = member(owner, "c@a.com")
    role = next(r["id"] for r in owner.get(f"{API}/roles").json() if r["name"] == "Auditor")
    body = {"user_id": cashier.user["id"], "role_id": role, "scope_type": "tenant", "minutes": 30,
            "reason": "stock check"}
    assert owner.post(f"{API}/elevations", json=body).status_code == 201
    assert cashier.get(f"{API}/roles").status_code == 200
    rows = owner.get(f"{API}/users/{cashier.user['id']}/effective-access").json()
    elevated = [r for r in rows if r["permission"] == "audit.view"]
    assert elevated[0]["via_role"] == "Auditor" and elevated[0]["expires_at"]
    assert owner.post(f"{API}/elevations", json={**body, "minutes": 481}).status_code == 422
    assert owner.post(f"{API}/elevations", json={**body, "user_id": owner.user["id"]}).status_code == 403
    with session_scope(owner.tenant["id"]) as db:
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "user.elevate")).one()
