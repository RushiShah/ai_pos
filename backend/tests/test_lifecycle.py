from sqlalchemy import text

from app.tenants import cli
from tests.conftest import PASSWORD

API = "/api/v1"


def test_audit_filters_and_pages(signup):
    owner = signup()
    for code in ["A", "B", "C"]:
        le = owner.get(f"{API}/legal-entities").json()[0]["id"]
        owner.post(f"{API}/branches", json={"legal_entity_id": le, "name": code, "code": code})
    first = owner.get(f"{API}/audit?entity_type=branch&limit=2").json()
    assert [e["after"]["code"] for e in first["items"]] == ["C", "B"]
    rest = owner.get(f"{API}/audit?entity_type=branch&limit=2&cursor={first['next_cursor']}").json()
    assert [e["after"]["code"] for e in rest["items"]] == ["A"] and rest["next_cursor"] is None
    assert owner.get(f"{API}/audit?limit=101").status_code == 422


def test_export_holds_only_this_tenant_and_no_secrets(signup):
    a = signup()
    signup("owner@b.com", business_name="Other Co")
    r = a.post(f"{API}/tenant/export")
    assert r.status_code == 200
    assert "owner@b.com" not in r.text and "Other Co" not in r.text
    for secret in ["password_hash", "token_hash", "csrf_token", "mfa_secret", "pin_hash", "$argon2"]:
        assert secret not in r.text
    assert r.json()["tables"]["branches"][0]["code"] == "MAIN"


def test_every_tenant_table_is_exported_or_deliberately_left_out(signup, owner_engine):
    a = signup()
    with owner_engine.connect() as db:
        tables = set(db.execute(text("SELECT table_name FROM information_schema.columns "
                                     "WHERE table_schema='public' AND column_name='tenant_id'")).scalars())
    exported = set(a.post(f"{API}/tenant/export").json()["tables"])
    assert tables - exported == {"auth_tokens"}


def test_suspended_and_closed_businesses_are_shut_out(signup, client):
    owner = signup()
    login = {"email": "owner@a.com", "password": PASSWORD}
    cli.set_status(owner.tenant["id"], "suspended")
    r = owner.get(f"{API}/tenant")
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_inactive"
    assert client.post(f"{API}/auth/login", json=login).status_code == 403
    cli.set_status(owner.tenant["id"], "active")
    assert owner.get(f"{API}/tenant").status_code == 200
    assert owner.post(f"{API}/tenant/close", json={"password": "wrong wrong wrong"}).status_code == 403
    assert owner.post(f"{API}/tenant/close", json={"password": PASSWORD}).status_code == 204
    assert client.post(f"{API}/auth/login", json=login).status_code == 403
