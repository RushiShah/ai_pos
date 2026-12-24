import time
from dataclasses import replace

import pyotp
import pytest
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD

API = "/api/v1"


def enrol(c):
    secret = c.post(f"{API}/me/mfa/setup", json={"password": PASSWORD}).json()["secret"]
    assert c.post(f"{API}/me/mfa/confirm", json={"code": pyotp.TOTP(secret).now()}).status_code == 204
    return secret


def login(c, email="owner@a.com", **extra):
    return c.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD, **extra})


def setting(c, key, value):
    return c.put(f"{API}/settings/{key}", json={"value": value})


def test_mfa_is_needed_and_a_code_works_only_once(signup, client):
    secret = enrol(signup())
    r = login(client)
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_required"
    code = pyotp.TOTP(secret).at(int(time.time()) + 30)
    assert login(client, totp=code).status_code == 200
    assert login(client, totp=code).status_code == 401


def test_required_mfa_limits_unenrolled_users_to_enrolment(signup, member):
    owner = signup()
    cashier = member(owner, "c@a.com")
    enrol(owner)
    assert setting(owner, "security.mfa_required", True).status_code == 200
    r = cashier.get(f"{API}/tenant")
    assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_enrolment_required"
    assert cashier.get(f"{API}/auth/me").status_code == 200
    enrol(cashier)
    assert cashier.get(f"{API}/tenant").status_code == 200


def test_requiring_mfa_needs_the_administrator_to_have_it(signup):
    assert setting(signup(), "security.mfa_required", True).status_code == 422


def test_revoked_session_is_refused(signup, client):
    owner = signup()
    assert login(client).status_code == 200
    sessions = owner.get(f"{API}/me/sessions").json()
    other = next(s for s in sessions if not s["current"])
    assert "token_hash" not in other and "csrf_token" not in other
    assert owner.delete(f"{API}/sessions/{other['id']}").status_code == 204
    assert client.get(f"{API}/auth/me").status_code == 401


def test_cannot_revoke_another_tenants_session(signup):
    a, b = signup(), signup("owner@b.com")
    theirs = a.get(f"{API}/me/sessions").json()[0]["id"]
    assert b.delete(f"{API}/sessions/{theirs}").status_code == 404
    assert a.get(f"{API}/auth/me").status_code == 200


def test_ip_allow_list(signup, app):
    owner = signup()
    office = TestClient(app, client=("10.0.0.5", 5000))
    r = login(office)
    office.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    bad = setting(owner, "security.ip_allowlist", ["10.0.0.0/24"])  # excludes the caller
    assert bad.status_code == 422
    assert setting(office, "security.ip_allowlist", ["nonsense"]).status_code == 422
    assert setting(office, "security.ip_allowlist", ["10.0.0.0/24"]).status_code == 200
    assert owner.get(f"{API}/tenant").status_code == 403
    assert login(TestClient(app)).status_code == 403
    assert office.get(f"{API}/tenant").status_code == 200


def test_security_events_are_per_tenant(signup, client):
    owner = signup()
    signup("owner@b.com")
    client.post(f"{API}/auth/login", json={"email": "owner@a.com", "password": "wrong wrong wrong"})
    events = owner.get(f"{API}/security/events").json()
    assert {e["email"] for e in events} == {"owner@a.com"}
    assert events[0]["success"] is False


def test_simulated_sso(signup, client, monkeypatch):
    from app.auth import sso
    from app.core.config import settings

    signup()
    start = f"{API}/auth/sso/mock/start?email=owner@a.com"
    assert client.get(start).status_code == 404  # off unless switched on
    monkeypatch.setattr(sso, "settings", replace(settings, sso_mock=True))
    url = client.get(start).json()["url"]
    assert client.get(url).status_code == 200
    assert client.get(url).status_code == 400  # single use
    nobody = client.get(f"{API}/auth/sso/mock/start?email=no@a.com").json()["url"]
    assert client.get(nobody).status_code == 401
    monkeypatch.setattr(sso, "settings", replace(settings, sso_mock=True, app_env="production"))
    assert client.get(start).status_code == 404


def test_app_is_production_unless_told_otherwise(monkeypatch):
    from app.core import config

    monkeypatch.delenv("APP_ENV")
    assert config.load().production
