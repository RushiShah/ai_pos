from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import PASSWORD, signup_body

API = "/api/v1/auth"


def test_signup_signs_in(signup):
    c = signup()
    me = c.get(f"{API}/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "owner@a.com"
    assert me.json()["tenant"]["currency"] == "KES"


def test_cookie_is_http_only(client):
    r = client.post(f"{API}/signup", json=signup_body())
    cookie = r.headers["set-cookie"].lower()
    assert "pos_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_same_email_in_any_case_is_taken(signup, client):
    signup("a@x.com")
    r = client.post(f"{API}/signup", json=signup_body("A@X.com"))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize("field,value", [
    ("currency", "XXQ"), ("currency", None), ("country", "ZZ"), ("country", None),
    ("timezone", "Mars/Base"), ("password", "123456789"), ("business_name", "   "),
])
def test_invalid_signup_is_rejected(client, field, value):
    body = signup_body()
    if value is None:
        del body[field]
    else:
        body[field] = value
    assert client.post(f"{API}/signup", json=body).status_code == 422


def test_validation_errors_do_not_echo_the_password(client):
    r = client.post(f"{API}/signup", json=signup_body(password="short-pw"))
    assert "short-pw" not in r.text


def test_wrong_password_and_unknown_email_look_the_same(signup, client):
    signup()
    a = client.post(f"{API}/login", json={"email": "owner@a.com", "password": "wrong password"})
    b = client.post(f"{API}/login", json={"email": "nobody@a.com", "password": "wrong password"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_login_works_and_sixth_failure_is_locked(signup, client):
    signup()
    good = {"email": "Owner@A.com", "password": PASSWORD}
    assert client.post(f"{API}/login", json=good).status_code == 200
    for _ in range(5):
        assert client.post(f"{API}/login", json={**good, "password": "nope nope nope"}).status_code == 401
    r = client.post(f"{API}/login", json=good)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "locked"


def test_state_change_needs_csrf_header(signup):
    c = signup()
    del c.headers["X-CSRF-Token"]
    r = c.post(f"{API}/logout")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


def test_logout_ends_the_session(signup):
    c = signup()
    token = c.cookies["pos_session"]
    assert c.post(f"{API}/logout").status_code == 204
    c.cookies.set("pos_session", token)
    assert c.get(f"{API}/me").status_code == 401


@pytest.mark.parametrize("minutes,status", [(29, 200), (31, 401)])
def test_idle_sessions_expire(signup, owner_engine, minutes, status):
    c = signup()
    with owner_engine.begin() as db:
        db.execute(text("UPDATE sessions SET last_seen_at = now() - :d"), {"d": timedelta(minutes=minutes)})
    assert c.get(f"{API}/me").status_code == status


def test_signup_and_login_are_recorded(signup, owner_engine):
    signup()
    with owner_engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM login_events WHERE success")).scalar_one() == 1
