# Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A business can sign up, set up branches and registers, invite staff with limited access and see an audit trail, with tenant isolation proven by tests.

**Architecture:** Modular monolith: one FastAPI app, one package per domain, shared PostgreSQL tables protected by row-level security. A Next.js web app calls `/api/v1` with a session cookie.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2 (sync), psycopg 3, Alembic, PostgreSQL 18, Redis, pytest; Next.js, React, TypeScript, Playwright, axe.

**Spec:** `docs/superpowers/specs/2026-12-24-foundation-design.md` (parent: `2026-12-24-platform-design.md`)

## Global Constraints

- Every tenant table has `tenant_id uuid not null`, `ENABLE` and `FORCE ROW LEVEL SECURITY`, and a policy on `current_setting('app.tenant_id', true)`.
- The app connects as role `pos_app` (no superuser, no BYPASSRLS, not table owner). Migrations run as `pos_owner`.
- `audit_events` grants `pos_app` only SELECT and INSERT.
- IDs are UUIDv7 (`app.core.ids.new_id()`). Timestamps are `timestamptz` in UTC.
- Money is `NUMERIC(19,4)` plus ISO 4217 currency; decimal strings in JSON.
- No default country or currency in code; sign-up requires both.
- Errors are `{"error": {"code": str, "message": str, "details": object|null}}`.
- State-changing requests need the session cookie and an `X-CSRF-Token` header.
- Passwords: Argon2id, minimum 10 characters. Session idle timeout 30 minutes by default. 5 failed sign-ins lock the email for 15 minutes.
- Simulated providers are marked "Simulated". `APP_ENV=production` refuses to start with a mock payment or tax provider.
- Text/background pairs meet 4.5:1. Buttons with white text use `#176B45`.
- Ports: PostgreSQL 5433, Redis 6380, API 8000, web 3000.

## Review Focus

1. A pooled connection reused by another tenant must see no rows from the previous one (Task 2).
2. A branch-scoped user's list calls must show only their branches, and fetching another branch by ID returns 404 (Task 6).
3. Deactivating a user ends their live session on the next request (Task 7).
4. Removing or deactivating the last tenant owner is refused (Task 7).
5. The same email signing up twice, in any letter case, gives one account and a clear 409 (Task 4).

## File Structure

```
docker-compose.yml, .env.example, README.md
backend/
  pyproject.toml, alembic.ini, migrations/versions/
  app/main.py                 app factory, routers, error handlers
  app/core/                   config, db, ids, errors, context, ratelimit
  app/providers/              base interfaces, mock email/sms/sso, registry
  app/audit/ auth/ access/ org/ users/ approvals/ settings_/ modules/ tenants/
      models.py, service.py, schemas.py, router.py (as needed)
  tests/                      one test_<domain>.py per domain, conftest.py
web/
  src/app/                    routes
  src/components/ui/          design system
  src/lib/                    api client, i18n, theme, contrast
  e2e/                        Playwright
```

All backend commands run in `backend/`: `.venv/Scripts/python -m pytest -q`.

---

### Task 1: Backend skeleton and database

**Files:** Create `docker-compose.yml`, `.env.example`, `backend/pyproject.toml`, `backend/app/{main.py,core/{config,db,ids,errors}.py}`, `backend/alembic.ini`, `backend/migrations/`; Test `backend/tests/{conftest.py,test_core.py}`

**Interfaces — Produces:**
- `settings` (`database_url`, `owner_database_url`, `redis_url`, `app_env`)
- `new_id() -> uuid.UUID`
- `AppError(status: int, code: str, message: str, details=None)`
- `db.session_scope(tenant_id: UUID | None = None) -> ContextManager[Session]` (commits on success, `set_config('app.tenant_id', ..., true)`)
- `create_app() -> FastAPI`; fixtures `client`, `db_reset`

- [ ] Write tests: `GET /api/v1/health` returns 200 `{"status":"ok","database":"ok"}`; unknown route returns the error shape with code `not_found`; 1000 `new_id()` values are version 7, unique and sorted by creation.
- [ ] Run; expect failure (no app).
- [ ] Implement; compose creates roles `pos_owner`, `pos_app` through an init script.
- [ ] Run; expect pass. Commit `feat: backend skeleton`.

### Task 2: Tenancy and row-level security

**Files:** Create `app/tenants/models.py`, `app/core/rls.py`, migration; Test `tests/test_tenancy.py`

**Interfaces — Produces:**
- `Tenant(id, name, status: 'active'|'suspended'|'closed', country, currency, locale, timezone, business_type, plan)`
- `TenantMixin` (column `tenant_id`), `enable_rls(op, table: str)` for migrations

- [ ] Tests: with context A, rows of B are invisible to SELECT, UPDATE and DELETE; INSERT with B's `tenant_id` under context A raises; no context returns zero rows; after a session for A, a new session on the same pool without context returns zero rows; `pos_app` has `rolbypassrls = false`.
- [ ] Run (fail), implement, run (pass), commit `feat: tenant isolation`.

### Task 3: Audit trail

**Files:** Create `app/audit/{models,service}.py`, migration; Test `tests/test_audit.py`

**Interfaces — Produces:** `audit.record(db, *, tenant_id, actor_id, action: str, entity_type: str, entity_id, before: dict|None=None, after: dict|None=None, ip: str|None=None) -> None`. Redacts keys containing `password`, `secret`, `token`, `pin`.

- [ ] Tests: record is stored; UPDATE and DELETE as `pos_app` raise permission errors; a rolled-back transaction leaves no entry; `password_hash` is stored as `"[redacted]"`; another tenant cannot read it.
- [ ] Run (fail), implement, run (pass), commit `feat: append-only audit`.

### Task 4: Sign-up, sign-in and sessions

**Files:** Create `app/auth/{models,passwords,service,router,schemas,deps}.py`, `app/core/{context,ratelimit}.py`, migration; Test `tests/test_auth.py`

**Interfaces — Produces:**
- Global tables (no RLS, used only by `app.auth`): `identities(user_id, tenant_id, email unique lower-case, password_hash, mfa_secret)`, `sessions(id, user_id, tenant_id, token_hash, csrf_token, ip, user_agent, created_at, last_seen_at, revoked_at)`, `login_events`
- Tenant table `users(id, tenant_id, email, name, status: 'invited'|'active'|'inactive')`
- `Ctx(tenant_id, user_id, session_id, ip)`; dependencies `current_ctx -> Ctx`, `tenant_db -> Session`
- `POST /auth/signup {business_name, owner_name, email, password, country, currency, locale, timezone, business_type}` → 201, sets cookie `pos_session` (httpOnly, SameSite=Lax), returns `{user, tenant, csrf_token}`
- `POST /auth/login {email, password, totp?}`, `POST /auth/logout`, `GET /auth/me`
- Fixture `signup(email) -> ApiUser` (client with cookie and CSRF header)

- [ ] Tests: signup returns 201 and `/auth/me` works; `A@x.com` after `a@x.com` returns 409 `email_taken`; missing `currency` or unknown code `XXQ` returns 422; 9-character password returns 422; wrong password and unknown email give the same 401 `invalid_credentials`; sixth attempt returns 429; POST without CSRF header returns 403 `csrf_failed`; logout then `/auth/me` returns 401; a session idle 31 minutes returns 401.
- [ ] Run (fail), implement (argon2-cffi; token `secrets.token_urlsafe(32)`, stored as SHA-256; limiter in Redis), run (pass), commit `feat: authentication`.

### Task 5: Roles, permissions and scopes

**Files:** Create `app/access/{catalog,models,service,router,schemas}.py`, migration; Test `tests/test_access.py`

**Interfaces — Produces:**
- `Action = view|create|edit|approve|void|refund|export|administer`; `catalog.register(resource: str, actions: list)`; `catalog.all() -> set[str]` of `"resource.action"`
- `roles(id, tenant_id, name, permissions text[], is_template)`, `role_assignments(user_id, role_id, scope_type: 'tenant'|'legal_entity'|'branch'|'warehouse'|'register', scope_id, expires_at)`
- `Scope(type, id)`; `access.can(db, ctx, permission: str, scope: Scope|None=None) -> bool`; `access.require(...)` raises 403 `forbidden`; `access.allowed_ids(db, ctx, permission, scope_type) -> set[UUID] | None` (None = all)
- Dependency `requires(permission: str)`; endpoints `GET/POST/PUT /roles`, `PUT /users/{id}/assignments`, `GET /permissions`
- Templates, seeded at signup: Owner, Head Office Admin, Branch Manager, Store Manager, Cashier, Sales Associate, Inventory Manager, Warehouse Operator, Purchasing Manager, Accountant, HR Manager, Waiter, Kitchen Staff, Auditor

- [ ] Tests: owner can everything; Auditor has only `view` and `export`; branch assignment grants that branch and its registers and warehouses, not others; expired assignment grants nothing; creating a role with a permission the caller lacks returns 403 `cannot_grant`; assigning a wider scope than the caller's returns 403; role changes are audited.
- [ ] Run (fail), implement, run (pass), commit `feat: role-based access`.

### Task 6: Organisation

**Files:** Create `app/org/{models,service,router,schemas}.py`, migration; Test `tests/test_org.py`

**Interfaces — Produces:** `legal_entities(name, trading_name, contact jsonb, tax_registrations jsonb)`, `branches(legal_entity_id, name, code, address, timezone, business_hours jsonb, holidays jsonb)`, `warehouses(branch_id, name)`, `registers(branch_id, name, code)`, `devices(register_id, name, device_code, revoked_at)`; business profile and branding on `PATCH /tenant`. CRUD under `/legal-entities`, `/branches`, `/warehouses`, `/registers`, `/devices`; archive instead of delete. Signup creates one legal entity and one branch.

- [ ] Tests: CRUD and audit for each; duplicate branch code returns 409; a Branch Manager of branch 1 lists only branch 1 and its registers, and gets 404 for branch 2 by ID; tenant B gets 404 on every tenant A ID; unknown time zone returns 422; a second tenant may reuse a branch code.
- [ ] Run (fail), implement, run (pass), commit `feat: organisation`.

### Task 7: Users, invitations, password reset, simulated email

**Files:** Create `app/providers/{base,mock,registry}.py`, `app/users/{service,router,schemas}.py`, migration; Test `tests/test_users.py`, `tests/test_providers.py`

**Interfaces — Produces:** `EmailProvider.send(to, subject, body) -> SendResult`, `SmsProvider.send(to, body)`; mock outbox table and `GET /dev/outbox` (404 in production); `POST /users/invite {email, name, assignments}`, `POST /auth/accept-invite {token, password}`, `POST /auth/forgot-password`, `POST /auth/reset-password`, `GET /users`, `POST /users/{id}/deactivate|activate`. Tokens single-use; invite 7 days, reset 1 hour.

- [ ] Tests: invited user accepts and signs in; reused or expired token returns 400 `invalid_token`; forgot-password returns 202 for unknown email; reset revokes all sessions; deactivated user's next request returns 401; deactivating or de-assigning the last Owner returns 409 `last_owner`; production mode with a mock payment provider fails to start.
- [ ] Run (fail), implement, run (pass), commit `feat: users and simulated providers`.

### Task 8: Approvals, elevation, effective access

**Files:** Create `app/approvals/{models,service,router}.py`, migration; Test `tests/test_approvals.py`

**Interfaces — Produces:** `PUT /me/pin {pin, password}` (4-8 digits); `approvals.request(db, ctx, action, permission, scope, payload) -> Approval`; `POST /approvals/{id}/decide {decision, approver_email, pin}`; `approvals.consume(db, ctx, approval_id, action, payload) -> None` (single use, 10-minute expiry, payload must match); `POST /elevations {user_id, role_id, scope, minutes<=480, reason}`; `GET /users/{id}/effective-access` → `[{permission, scope_type, scope_id, via_role, expires_at}]`

- [ ] Tests: requester cannot approve own request (403 `self_approval`); approver lacking permission gets 403; wrong PIN five times locks; consume twice or with altered payload returns 409; elevation expires and is audited; effective access matches `access.can`.
- [ ] Run (fail), implement, run (pass), commit `feat: approvals`.

### Task 9: MFA, device sessions, security history, IP rules, simulated SSO

**Files:** Modify `app/auth/*`; Create `app/providers/sso.py`, migration; Test `tests/test_security.py`

**Interfaces — Produces:** `POST /me/mfa/setup|confirm|disable`; `GET /me/sessions`, `DELETE /sessions/{id}`; `GET /security/events`; settings `security.mfa_required`, `security.idle_minutes`, `security.ip_allowlist`; `GET /auth/sso/mock/start|callback`

- [ ] Tests: with MFA on, password alone returns 401 `mfa_required`; a TOTP code cannot be replayed; revoked session returns 401; tenant-required MFA limits an unenrolled user to enrolment endpoints; request from outside the allow-list returns 403; setting an allow-list that excludes the caller returns 422; SSO signs in an existing user only and is refused in production.
- [ ] Run (fail), implement (pyotp), run (pass), commit `feat: account security`.

### Task 10: Settings and modules

**Files:** Create `app/settings_/{registry,service,router}.py`, `app/modules/{manifest,registry,service,router}.py`, migration; Test `tests/test_settings_modules.py`

**Interfaces — Produces:** `define(key: str, type, default, scopes: list)`; `get(db, tenant_id, key, *, legal_entity_id=None, branch_id=None, register_id=None)`; `PUT /settings/{key}`; `ModuleManifest(key, name, description, features, permissions, settings, requires: list[str], min_plan: str)`; `GET /modules`, `POST /modules/{key}/activate|deactivate`; dependency `requires_module(key)`

- [ ] Tests: register overrides branch overrides legal entity overrides tenant overrides default; wrong type returns 422; activation with missing dependency returns 409 naming it; deactivating a module others need returns 409; plan too low returns 402 `plan_required`; reactivation keeps prior settings. Manifests exist for the eight PRD §3.2 modules, marked `available: false` until built (activation returns 409 `not_available`); a test-only manifest covers activation.
- [ ] Run (fail), implement, run (pass), commit `feat: settings and modules`.

### Task 11: Audit view and tenant lifecycle

**Files:** Create `app/audit/router.py`, `app/tenants/{service,router}.py`; Test `tests/test_lifecycle.py`

**Interfaces — Produces:** `GET /audit?entity_type&actor_id&from&to&cursor&limit<=100`; `POST /tenant/export` → JSON of every tenant table, secrets omitted; `POST /tenant/close {password}`; `python -m app.tenants.cli suspend|resume <tenant_id>`

- [ ] Tests: filters and cursor paging; export contains no other tenant's rows and no hashes; a test fails if a table with `tenant_id` is missing from the export; suspended or closed tenant gets 403 `tenant_inactive`.
- [ ] Run (fail), implement, run (pass), commit `feat: audit view and lifecycle`.

### Task 12: Web design system

**Files:** Create `web/` (Next.js, TypeScript), `src/styles/tokens.css`, `src/lib/{theme,contrast,i18n,api}.ts`, `src/components/ui/{Button,Field,Select,DataTable,Dialog,Drawer,Toast,States,AppShell}.tsx`; Test `src/**/*.test.ts(x)` (Vitest)

**Interfaces — Produces:** `themes: 'fresh'|'modern'|'orange'`; `contrastRatio(fg, bg): number`; `api<T>(path, {method?, body?}): Promise<T>` adding the CSRF header and throwing `ApiError{status, code, message}`; `t(key, params?)`; `/api/*` proxied to port 8000

- [ ] Tests: every theme's text/background pairs are >= 4.5; a custom accent below 4.5 is rejected; `api` sends CSRF and parses the error shape; dialog traps focus and closes on Escape; DataTable shows loading, empty and error states.
- [ ] Run (fail), implement (CSS logical properties only, for right-to-left), run (pass), commit `feat: design system`.

### Task 13: Web account screens

**Files:** Create routes `/signup`, `/login`, `/accept-invite`, `/forgot-password`, `/reset-password`, `/account/security`; Test `web/e2e/account.spec.ts`

- [ ] Tests: sign up reaches the dashboard; wrong password shows the message; reset through the simulated outbox works; axe reports no serious violations; no horizontal scroll at 390px.
- [ ] Run (fail), implement (country, currency and time zone pickers from `Intl.supportedValuesOf` and a country list), run (pass), commit `feat: account screens`.

### Task 14: Web administration screens

**Files:** Create routes `/`, `/organisation`, `/users`, `/users/[id]`, `/roles`, `/approvals`, `/settings`, `/modules`, `/audit`; Test `web/e2e/admin.spec.ts`

- [ ] Tests: owner adds a branch and register, invites a branch manager; that manager signs in and sees only their branch and no Modules link; theme change persists; audit lists the invitation; axe and 390px checks per route.
- [ ] Run (fail), implement, run (pass), commit `feat: administration screens`.

### Task 15: Whole-system verification

**Files:** Create `README.md`, `.github/workflows/ci.yml`

- [ ] Add a test that every non-public route requires a session and every tenant table has forced RLS.
- [ ] From an empty database: compose up, migrate, backend tests, web tests, build, e2e. All pass.
- [ ] README: run steps, what is simulated, what is not built yet. Commit `docs: run and verify`.
