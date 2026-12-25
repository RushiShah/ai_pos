import logging

from fastapi.testclient import TestClient

from tests.pos_helpers import API


def test_replies_carry_security_headers_and_a_request_id(client):
    r = client.get(f"{API}/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"] and r.headers["Cache-Control"] == "no-store"
    assert len(r.headers["X-Request-ID"]) >= 8
    assert client.get(f"{API}/health", headers={"X-Request-ID": "abc12345"}).headers["X-Request-ID"] == "abc12345"


def test_oversized_requests_are_refused_and_requests_are_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="pos.request"):
        r = client.post(f"{API}/auth/login", content=b"x" * 6_000_000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert any('"status": 413' in m for m in caplog.messages)


def test_readiness_checks_what_the_service_needs(client):
    assert client.get(f"{API}/ready").json() == {"database": "ok", "redis": "ok"}



def test_one_business_cannot_take_the_whole_service(signup, monkeypatch):
    from app.auth import deps

    owner = signup()
    monkeypatch.setattr(deps, "TENANT_PER_MINUTE", 2)
    replies = [owner.get(f"{API}/branches").status_code for _ in range(4)]
    assert replies[-1] == 429 and replies[0] == 200
    assert signup("b@b.com").get(f"{API}/branches").status_code == 200
