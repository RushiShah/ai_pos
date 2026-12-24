import re

from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import PASSWORD

API = "/api/v1"


def role_id(owner, name):
    return next(r["id"] for r in owner.get(f"{API}/roles").json() if r["name"] == name)


def emailed_token(client, to):
    mail = [m for m in client.get(f"{API}/dev/outbox").json() if m["to"] == to][0]
    assert mail["simulated"] is True
    return re.search(r"token=([\w-]+)", mail["body"]).group(1)


def invite(owner, email, role="Cashier", **scope):
    body = {"email": email, "name": "New Person",
            "assignments": [{"role_id": role_id(owner, role), "scope_type": "tenant", **scope}]}
    return owner.post(f"{API}/users/invite", json=body)


def accept(client, token, password=PASSWORD):
    return client.post(f"{API}/auth/accept-invite", json={"token": token, "password": password})


def login(client, email, password=PASSWORD):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def test_invited_user_accepts_once_and_signs_in(signup, client):
    owner = signup()
    assert invite(owner, "new@a.com").status_code == 201
    assert login(client, "new@a.com").status_code == 401
    token = emailed_token(client, "new@a.com")
    assert accept(client, token).status_code == 204
    assert login(client, "new@a.com").status_code == 200
    again = accept(client, token, "another password")
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_token"


def test_expired_invitation_is_refused(signup, client, owner_engine):
    owner = signup()
    invite(owner, "new@a.com")
    token = emailed_token(client, "new@a.com")
    with owner_engine.begin() as db:
        db.execute(text("UPDATE auth_tokens SET expires_at = now() - interval '1 minute'"))
    assert accept(client, token).status_code == 400


def test_invite_with_taken_email_conflicts(signup):
    owner = signup()
    signup("owner@b.com")
    assert invite(owner, "owner@b.com").status_code == 409


def test_forgot_password_never_reveals_accounts(signup, client):
    signup()
    for email in ["owner@a.com", "ghost@a.com"]:
        assert client.post(f"{API}/auth/forgot-password", json={"email": email}).status_code == 202
    assert [m["to"] for m in client.get(f"{API}/dev/outbox").json()] == ["owner@a.com"]


def test_reset_password_ends_every_session(signup, client):
    owner = signup()
    client.post(f"{API}/auth/forgot-password", json={"email": "owner@a.com"})
    token = emailed_token(client, "owner@a.com")
    body = {"token": token, "password": "brand new password"}
    assert client.post(f"{API}/auth/reset-password", json=body).status_code == 204
    assert owner.get(f"{API}/auth/me").status_code == 401
    assert login(client, "owner@a.com").status_code == 401


def test_deactivated_user_is_signed_out_at_once(signup, member):
    owner = signup()
    cashier = member(owner, "c@a.com")
    assert cashier.get(f"{API}/auth/me").status_code == 200
    assert owner.post(f"{API}/users/{cashier.user['id']}/deactivate").status_code == 200
    assert cashier.get(f"{API}/auth/me").status_code == 401
    assert owner.post(f"{API}/users/{cashier.user['id']}/activate").status_code == 200
    assert cashier.get(f"{API}/auth/me").status_code == 401


def test_last_owner_cannot_be_removed(signup, member):
    owner = signup()
    me = owner.user["id"]
    r = owner.post(f"{API}/users/{me}/deactivate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_owner"
    r = owner.put(f"{API}/users/{me}/assignments", json=[])
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_owner"
    second = member(owner, "o2@a.com", "Owner")
    assert second.post(f"{API}/users/{me}/deactivate").status_code == 200


def test_branch_manager_manages_only_their_people(signup, member, org):
    owner = signup()
    o = org(owner)
    manager = member(owner, "m@a.com", "Branch Manager", "branch", o["b1"])
    mine = member(owner, "c1@a.com", "Cashier", "branch", o["b1"])
    other = member(owner, "c2@a.com", "Cashier", "branch", o["b2"])
    emails = {u["email"] for u in manager.get(f"{API}/users").json()}
    assert emails == {"m@a.com", "c1@a.com"}
    assert manager.post(f"{API}/users/{other.user['id']}/deactivate").status_code == 404
    assert manager.post(f"{API}/users/{owner.user['id']}/deactivate").status_code == 404
    assert manager.post(f"{API}/users/{mine.user['id']}/deactivate").status_code == 200
    assert invite(manager, "w@a.com").status_code == 403
    assert invite(manager, "w@a.com", scope_type="branch", scope_id=o["b1"]).status_code == 201
