# Sub-project 1 design: Foundation

Date: 2026-12-24. Parent: [platform design](2026-12-24-platform-design.md).

## Intent

Everything later sub-projects stand on: who the tenant is, who the user is, what they may do, what happened, and how the product looks. Done means a business can sign up, set up its branches and registers, invite staff with limited access, and see an audit trail, with isolation proven by tests.

## Approaches considered

| Question | Chosen | Alternative and why not |
|---|---|---|
| Tenant isolation | Shared tables with row-level security | A schema or database per tenant: stronger wall, but migrations and operations grow with every tenant |
| Sign-in | Server-side sessions, hashed opaque token in an httpOnly cookie, CSRF token | JWT: revoking a device or session needs extra machinery the PRD requires anyway |
| Permissions | Own role/permission/scope tables | External policy engine: another service to run for rules that fit in a few tables |

These are builder calls, not yet confirmed by the owner. Approval of this document confirms them.

## Scope

**Tenant and organisation (PRD §5)**
- Sign-up creates a tenant, its owner, a first legal entity and branch.
- Legal entities and tax registrations, branches, warehouses, registers, devices.
- Business profile, type, logo, receipt branding, business hours, holidays, time zone, currency, locale.
- Suspend, close and export a tenant.

**Sign-in and users (PRD §6)**
- Email and password (Argon2id). Password reset. TOTP multi-factor, with tenant enforcement policy.
- Invite, activate, deactivate users. Device and session list and revocation. Idle timeout.
- Rate limiting and lockout. Login history and security events. Optional IP allow-list.
- SSO through a mock identity provider.

**Permissions (PRD §2.3)**
- Permission = resource + action (view, create, edit, approve, void, refund, export, administer).
- Roles assigned at platform, tenant, legal entity, branch, warehouse or register scope. Built-in templates for the PRD personas, plus custom roles.
- Approval by manager PIN or password for configured actions. The requester cannot approve their own request.
- Temporary elevation with expiry, audited. "Effective access" view.
- Cannot grant a permission or scope you do not hold.

**Audit**
- Append-only; the application role cannot update or delete entries. Written in the same transaction as the change.

**Settings and modules (PRD §3)**
- Typed settings inherited tenant → legal entity → branch → register.
- Module manifest: features, permissions, settings, dependencies, plan requirement. Activation checks dependencies; deactivation never deletes data.

**Design system and screens (PRD §4)**
- Tokens and three theme presets: Fresh Green (default), Modern Green, Warm Orange. Tenant logo and accent colour, rejected if contrast is too low.
- Components: forms, data table, dialog, drawer, toast, empty/loading/error states, navigation.
- Screens: sign-up, sign-in, organisation setup, users and roles, effective access, settings, modules, audit log, dashboard shell.
- English first, all strings translatable, right-to-left safe layout.

**Simulated providers:** email, SMS and SSO, with an in-app outbox to read invitations and reset links in development.

## Colour adjustment

The PRD requires accessible contrast and allows the suggested colours to be refined. Measured against the 4.5:1 rule for normal text:

| Pair | Ratio | Change |
|---|---|---|
| White on `#218C5A` | 4.23 | Buttons with white text use `#176B45` (6.51) |
| White on `#F28C28` | 2.45 | Orange surfaces use dark text `#202923` (6.10) |
| White on `#D64545` | 4.38 | Danger buttons use a darker red |
| `#D98A19` text on white | 2.76 | Warning text uses a darker amber with an icon |

The Warm Orange preset follows the same rule.

## Layout

`backend/` (app with one package per domain, migrations, tests), `web/` (Next.js app and end-to-end tests), `docker-compose.yml`, `docs/`.

## Testing

Test-first. Backend tests run against real PostgreSQL. Required: cross-tenant access attempts on every tenant endpoint and directly in SQL, permission scope tests, audit immutability, browser tests for sign-up through staff invitation, and automated accessibility checks.

## Not in this sub-project

Catalog, checkout, offline sync (sub-project 2). Real provider adapters. Subscription billing (sub-project 9); modules only record a required plan. Cloud deployment.
