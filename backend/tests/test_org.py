import pytest
from sqlalchemy import select

from app.audit.models import AuditEvent
from app.core.db import session_scope

API = "/api/v1"


def created(client, path, body):
    r = client.post(f"{API}/{path}", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_crud_and_audit_for_every_level(signup):
    owner = signup()
    le = created(owner, "legal-entities", {"name": "Acme Exports"})
    branch = created(owner, "branches", {"legal_entity_id": le["id"], "name": "Port", "code": "PORT"})
    assert branch["timezone"] == "Africa/Nairobi"
    wh = created(owner, "warehouses", {"branch_id": branch["id"], "name": "Back room"})
    till = created(owner, "registers", {"branch_id": branch["id"], "name": "Till 1", "code": "T1"})
    device = created(owner, "devices", {"register_id": till["id"], "name": "Tablet", "device_code": "D-1"})
    for path, row in [("legal-entities", le), ("branches", branch), ("warehouses", wh),
                      ("registers", till), ("devices", device)]:
        r = owner.patch(f"{API}/{path}/{row['id']}", json={"name": "Renamed"})
        assert r.status_code == 200 and r.json()["name"] == "Renamed"
        assert owner.post(f"{API}/{path}/{row['id']}/archive").status_code == 200
        assert row["id"] not in [x["id"] for x in owner.get(f"{API}/{path}").json()]
    with session_scope(owner.tenant["id"]) as db:
        actions = {e.action for e in db.scalars(select(AuditEvent))}
    for kind in ["legal_entity", "branch", "warehouse", "register", "device"]:
        assert {f"{kind}.create", f"{kind}.update", f"{kind}.archive"} <= actions


def test_branch_codes_are_unique_per_tenant_only(signup):
    a, b = signup(), signup("owner@b.com")
    le = a.get(f"{API}/legal-entities").json()[0]
    r = a.post(f"{API}/branches", json={"legal_entity_id": le["id"], "name": "Again", "code": "MAIN"})
    assert r.status_code == 409
    assert b.get(f"{API}/branches").json()[0]["code"] == "MAIN"


def test_unknown_time_zone_and_null_name_are_rejected(signup):
    owner = signup()
    branch = owner.get(f"{API}/branches").json()[0]
    for body in [{"timezone": "Mars/Base"}, {"name": None}]:
        assert owner.patch(f"{API}/branches/{branch['id']}", json=body).status_code == 422


def test_branch_manager_sees_only_their_branch(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    assert [b["id"] for b in manager.get(f"{API}/branches").json()] == [o["b1"]]
    assert [r["id"] for r in manager.get(f"{API}/registers").json()] == [o["r1"]]
    assert manager.get(f"{API}/branches/{o['b2']}").status_code == 404
    assert manager.patch(f"{API}/registers/{o['r2']}", json={"name": "x"}).status_code == 404
    assert manager.post(f"{API}/registers", json={"branch_id": o["b2"], "name": "n", "code": "N"}).status_code == 404
    assert manager.patch(f"{API}/branches/{o['b1']}", json={"name": "x"}).status_code == 403


@pytest.mark.parametrize("path,key", [("branches", "b1"), ("registers", "r1"), ("warehouses", "w1"),
                                      ("legal-entities", "legal_entity")])
def test_other_tenant_gets_404(signup, org, path, key):
    a, b = signup(), signup("owner@b.com")
    o = org(a)
    assert b.get(f"{API}/{path}/{o[key]}").status_code == 404
    assert b.patch(f"{API}/{path}/{o[key]}", json={"name": "mine now"}).status_code == 404


def test_cannot_create_under_another_tenants_parent(signup, org):
    a, b = signup(), signup("owner@b.com")
    o = org(a)
    r = b.post(f"{API}/registers", json={"branch_id": o["b1"], "name": "n", "code": "N"})
    assert r.status_code == 404


def test_business_profile_and_branding(signup, member):
    owner = signup()
    r = owner.patch(f"{API}/tenant", json={"profile": {"trading_name": "Acme Shop"},
                                           "branding": {"accent": "#176B45"}})
    assert r.status_code == 200 and r.json()["profile"]["trading_name"] == "Acme Shop"
    assert owner.patch(f"{API}/tenant", json={"branding": {"accent": "#F28C28"}}).status_code == 422
    cashier = member(owner, "c@a.com")
    assert cashier.patch(f"{API}/tenant", json={"name": "x"}).status_code == 403
