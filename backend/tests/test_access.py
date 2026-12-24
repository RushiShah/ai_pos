from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from app.access import catalog, service as access
from app.audit.models import AuditEvent
from app.core.context import Ctx
from app.core.db import session_scope
from app.core.model import now

API = "/api/v1"


def check(user, fn, *args):
    ctx = Ctx(UUID(user.tenant["id"]), UUID(user.user["id"]), UUID(int=0), None)
    with session_scope(ctx.tenant_id) as db:
        return fn(db, ctx, *args)


def can(user, permission, type=None, id=None):
    return check(user, access.can, permission, access.Scope(type, UUID(id)) if type else None)


def test_owner_can_everything(signup):
    owner = signup()
    assert all(can(owner, p) for p in catalog.all_permissions())


def test_auditor_only_views_and_exports(signup, member):
    auditor = member(signup(), "au@a.com", "Auditor")
    held = {p for p in catalog.all_permissions() if can(auditor, p)}
    assert held and {p.split(".")[1] for p in held} == {"view", "export"}


def test_branch_scope_covers_its_own_registers_and_warehouses(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    assert can(manager, "registers.view", "branch", o["b1"])
    assert can(manager, "registers.view", "register", o["r1"])
    assert can(manager, "registers.view", "warehouse", o["w1"])
    assert not can(manager, "registers.view", "branch", o["b2"])
    assert not can(manager, "registers.view", "register", o["r2"])
    assert not can(manager, "registers.view")
    assert check(manager, access.allowed_ids, "registers.view", "register") == {UUID(o["r1"])}
    assert check(owner, access.allowed_ids, "registers.view", "register") is None


def test_legal_entity_scope_covers_its_branches(signup, member, org):
    owner = signup()
    o = org(owner)
    head = member(owner, "h@a.com", "Head Office Admin", "legal_entity", o["legal_entity"])
    assert can(head, "branches.view", "register", o["r2"])


def test_expired_assignment_grants_nothing(signup, member):
    user = member(signup(), "t@a.com", "Auditor", expires_at=now() - timedelta(minutes=1))
    assert not can(user, "audit.view")


def test_cannot_create_a_role_beyond_your_own_permissions(signup, member):
    owner = signup()
    r = owner.post(f"{API}/roles", json={"name": "Role admin", "permissions": ["roles.create", "roles.view"]})
    assert r.status_code == 201
    limited = member(owner, "r@a.com", "Role admin")
    bad = limited.post(f"{API}/roles", json={"name": "Boss", "permissions": ["tenant.administer"]})
    assert bad.status_code == 403
    assert bad.json()["error"]["code"] == "cannot_grant"


def test_cannot_assign_a_wider_scope_than_your_own(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    target = member(owner, "c@a.com", "Cashier", "branch", o["b1"])
    cashier = next(r["id"] for r in owner.get(f"{API}/roles").json() if r["name"] == "Cashier")
    url = f"{API}/users/{target.user['id']}/assignments"
    for scope in [{"scope_type": "tenant"}, {"scope_type": "branch", "scope_id": o["b2"]}]:
        assert manager.put(url, json=[{"role_id": cashier, **scope}]).status_code == 403
    ok = manager.put(url, json=[{"role_id": cashier, "scope_type": "register", "scope_id": o["r1"]}])
    assert ok.status_code == 200


def test_role_changes_are_audited(signup):
    owner = signup()
    owner.post(f"{API}/roles", json={"name": "Stock", "permissions": ["inventory.view"]})
    with session_scope(owner.tenant["id"]) as db:
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "role.create")).one()


def test_templates_cannot_be_edited_and_unknown_permissions_fail(signup):
    owner = signup()
    role = next(r for r in owner.get(f"{API}/roles").json() if r["name"] == "Cashier")
    assert owner.put(f"{API}/roles/{role['id']}", json={"name": "x", "permissions": []}).status_code == 409
    assert owner.post(f"{API}/roles", json={"name": "y", "permissions": ["nope.view"]}).status_code == 422


def test_cashier_cannot_manage_roles(signup, member):
    cashier = member(signup(), "c@a.com")
    assert cashier.get(f"{API}/roles").status_code == 403
