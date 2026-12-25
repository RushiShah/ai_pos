"""Whole-app rules that new code must not break."""
import uuid

from sqlalchemy import text

PUBLIC = {
    "/health", "/ready", "/reference", "/platform/login", "/dev/outbox", "/auth/signup", "/auth/login", "/auth/accept-invite",
    "/pos/bootstrap", "/pos/sales", "/pos/cancellations", "/pos/documents",
    "/pos/authorisations", "/pos/authorisations/{id}", "/pos/authorisations/{id}/reverse", "/pos/gift-cards",
    "/pos/gift-cards/{code}", "/pos/customers/{id}/topup", "/pos/customers/{id}/redeem", "/pos/attendance", "/pos/tips", "/pos/balances", "/pos/sales/{id}/payments",
    "/pos/documents/{id}/deposit", "/pos/sales/{id}/receipt", "/pos/shifts", "/pos/shifts/close",
    "/pos/shifts/{id}", "/pos/cash",
    "/pos/returns", "/pos/returns/quote", "/pos/returns/search", "/pos/returns/sale/{ref}", "/pos/documents/{id}/refund",  # device token, checked in test_pos
    "/auth/forgot-password", "/auth/reset-password", "/auth/email-link", "/auth/email-link/use", "/auth/sso/mock/start", "/auth/sso/mock/callback",
}
# sign-in tables: read before the tenant is known, touched only by app.auth
GLOBAL_WITH_TENANT_ID = {"identities", "sessions", "auth_tokens", "login_events"}


def test_every_other_route_needs_a_session(app, client):
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        short = path.removeprefix("/api/v1")
        if short in PUBLIC:
            continue
        url = path
        for name in ["id", "user_id", "role_id", "session_id", "approval_id"]:
            url = url.replace("{%s}" % name, str(uuid.uuid4()))
        url = url.replace("{key}", "x")
        for method in methods:
            r = client.request(method.upper(), url, json={})
            assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
            checked += 1
    assert checked > 50


def test_every_tenant_table_has_forced_row_level_security(owner_engine):
    with owner_engine.connect() as db:
        rows = db.execute(text("""
            SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity
            FROM pg_class c JOIN information_schema.columns col
              ON col.table_name = c.relname AND col.table_schema = 'public' AND col.column_name = 'tenant_id'
            WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace""")).all()
    unprotected = {name for name, protected in rows if not protected}
    assert unprotected == GLOBAL_WITH_TENANT_ID
