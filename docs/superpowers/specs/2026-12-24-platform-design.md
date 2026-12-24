# Platform design: POS and business operations platform

Date: 2026-12-24. Source of requirements: [requirements.md](../../../requirements.md) (the "PRD").

## Intent

Build the complete PRD for a client. No section is dropped. The work is split into sub-projects only to set the build order.

## Goals, non-goals, anti-goals

**Goals**
- Every PRD section delivered by the end of sub-project 9.
- One codebase for all industries; industries are modules switched on per tenant.
- The client can try real selling workflows after sub-project 2.

**Non-goals** (the PRD itself excludes or defers these)
- Replacing a full accounting/ERP system (PRD §15).
- Certified payment card handling; raw card data is never stored (PRD §6).
- Claiming legal compliance for any country or for pharmacy without specialist sign-off (PRD §16.4, §22.3).

**Anti-goals** (would make this a failure even if it works)
- A billing app with features bolted on.
- A dated or crowded UI.
- A simulated integration that can be mistaken for a real one.

## Constraints

- Where an API key or external account is needed, use a mock or simulated provider (client decision).
- Money is decimal, never binary floating point.
- Tenant data is isolated; access is least privilege.
- Financial and stock history is append-only.

## Approaches considered

| Approach | Gain | Cost |
|---|---|---|
| **A. Working sales path first, then widen (chosen)** | Early trial by the client; offline problems found while cheap | Some early screens revisited |
| B. PRD §30 phase order as written | Maps directly to the document | Offline and hardware arrive late and risk reworking checkout |
| C. All modules side by side | None that holds up | Every module depends on an unstable core |

A was chosen by the client-side owner on 2026-12-24.

## Sub-projects, in order

| # | Sub-project | PRD sections |
|---|---|---|
| 1 | Foundation: tenants, organisation, sign-in, roles, approvals, audit, settings, modules, design system | 2, 3, 4.1-4.2, 4.4, 5, 6 |
| 2 | Sales path: catalog, checkout, cash, tax, receipts, stock ledger, offline POS and sync | 4.3, 7, 8.1, 8.3, 20 |
| 3 | Returns, shifts, payment gateways, hardware | 8.2, 8.4, 9, 21 |
| 4 | Full inventory and purchasing | 10, 11 |
| 5 | Customers, promotions, staff, finance, reports, notifications | 12-15, 18, 23 |
| 6 | Industry modules, one at a time: retail, restaurant, salon, wholesale, pharmacy, repair, gym, hospitality | 16 |
| 7 | Omnichannel, public API, webhooks, integrations | 17, 25 |
| 8 | AI assistant, forecasting, anomaly detection, controlled actions | 19 |
| 9 | Subscriptions, platform administration, country packs, localisation | 22, 24 |

PRD sections 26-29 and 32 (data principles, non-functional, architecture, testing, definition of done) apply to every sub-project. Hospitality is listed in PRD §3.2 but has no feature list in §16; its scope needs the client's input before sub-project 6 reaches it.

Each sub-project gets its own design, plan, build and review.

## Architecture (all sub-projects)

- **Shape:** modular monolith. One FastAPI application, one PostgreSQL database, background worker. Each domain is a package with a public service interface; domains do not query each other's tables.
- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, Redis.
- **Web:** Next.js, React, TypeScript. The POS is an installable PWA with IndexedDB for offline data.
- **Local run:** Docker Compose for PostgreSQL and Redis.
- **API:** REST under `/api/v1`, consistent error body, idempotency keys on state-changing calls that can be retried.
- **Events:** transactional outbox; the worker delivers to notifications, webhooks and AI jobs.
- **Tenancy:** shared database, `tenant_id` on every tenant row, enforced twice: in application queries and by PostgreSQL row-level security. The application's database role cannot bypass it.
- **Money:** `NUMERIC(19,4)` plus currency code; decimal strings in JSON.
- **Time:** stored in UTC, shown in the branch time zone.
- **IDs:** UUIDv7, so a device can create them while offline.

## Offline rules (designed now, built in sub-project 2)

- Each POS device is registered and has its own identity and receipt number series.
- Offline sales carry client-generated IDs; the server accepts each exactly once.
- Offline tender is cash only. Card and other verified payments are blocked.
- The server is authoritative for catalog, price, tax configuration and permissions.
- A completed offline sale keeps its price and tax snapshot and is never rejected silently. Problems (for example stock going negative) are flagged for reconciliation.

## Any country, any currency

Client decision (2026-12-24): the product is universal and has no launch country.

- Each tenant chooses country, currency, locale, time zone and language. No default is assumed in code.
- Currencies follow ISO 4217, including 0, 2 and 3 decimal places.
- Taxes are tenant data: named components, rates, inclusive or exclusive, compound, rounding rule and effective dates. A business in any country can configure its own.
- Country packs are optional presets and government-system adapters. They are not needed to sell, and none is claimed compliant without specialist sign-off.

## Simulated providers

Every external service sits behind an interface: email, SMS, WhatsApp, push, payment gateway and terminal, government tax system, language model, shipping, marketplace, accounting, SSO, printer and other hardware.

- Each has a mock implementation with predictable outcomes, including failures (decline, timeout), so error handling is tested.
- Screens and records that used a mock are visibly marked "Simulated".
- The application refuses to start in production mode with a mock payment or tax provider.
- Real adapters are added when the client supplies accounts and keys.

## Needs the client

- First industry modules to prioritise (before sub-project 6).
- Provider accounts, hosting region, hardware models (when going live).

## Left to the builder

Table and endpoint details, library choices within the stack, screen layouts within the design system. PRD §33 items not listed above are decided in the sub-project that first needs them.
