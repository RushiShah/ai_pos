# Catalog, Tax and Stock Implementation Plan (sub-project 2, stage A)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A business can set up its taxes, load products and prices, and record stock.

**Architecture:** Three new backend domains (`tax`, `catalog`, `stock`) following the foundation patterns: tenant tables with forced RLS, audit on every change, permissions checked in services. The tax calculation is a pure function with examples in a JSON file that stage B's till code will also run.

**Tech Stack:** as the foundation plan.

**Spec:** `docs/superpowers/specs/2026-12-24-sales-path-design.md` (stage 2A).

## Global Constraints

- All of the foundation plan's constraints apply (RLS, audit, UUIDv7, error shape, CSRF).
- Money `NUMERIC(19,4)`, quantities `NUMERIC(12,3)`, decimal strings in JSON, never float.
- Currency decimals come from `reference.minor_units(tenant.currency)`.
- No country's tax rules in code. SKU and barcode unique per business.
- Stock movements are append-only: `pos_app` gets SELECT and INSERT only.
- Cost and margin are sent only to users with `costs.view`.

## Review Focus

1. Totals must add up: net + taxes = total on every example, including inclusive prices and order discounts (Task 1).
2. Two simultaneous withdrawals must not take stock below zero (Task 5).
3. A CSV import with one bad row changes nothing and names the row (Task 4).
4. Cost must not leak through list, search, export or audit to someone without `costs.view` (Tasks 3, 4).
5. An ID from another business (tax category, category, warehouse, component) is refused (Tasks 2-5).

---

### Task 1: Tax and totals calculation
**Files:** `backend/app/tax/engine.py`, `shared/tax-examples.json`, `backend/tests/test_tax_engine.py`
**Produces:** `calculate(lines, *, inclusive: bool, rounding: 'half_up'|'half_even', level: 'line'|'total', minor_units: int, order_discount=Decimal(0), cash_step=Decimal(0)) -> Totals{lines, net, taxes{name: amount}, total, rounding, payable}`; line = `{quantity, unit_price, discount, components:[{name, rate, compound}]}`.
- [ ] Examples: inclusive, exclusive, compound, order discount split, 0/2/3 decimals, half-even, per-total rounding, cash step 0.05. Watch fail, implement, pass, commit.

### Task 2: Tax categories and tax settings
**Files:** `app/tax/{models,service,router}.py`, migration 0009, `tests/test_tax_api.py`
**Produces:** `GET/POST /tax-categories`, `POST /tax-categories/{id}/rates {effective_from, components}`; `tax.components_for(db, category_id, on: date) -> list`; settings `tax.prices_include_tax`, `tax.rounding_mode`, `tax.rounding_level`, `tax.cash_rounding_step`; permissions `taxes.view|edit`.
- [ ] Tests: latest rate on or before the date applies; past rate sets are not changed; duplicate date 409; rate below 0 or above 100 is 422; cashier cannot edit. TDD, commit.

### Task 3: Products, variants, barcodes, bundles
**Files:** `app/catalog/{models,service,router,schemas}.py`, migration 0010, `tests/test_catalog.py`
**Produces:** `/categories`, `/brands`, `/units` (with `base_unit_id`, `factor`); `GET /products?search=&category_id=&archived=`, `POST /products`, `GET|PATCH /products/{id}`, `POST /products/{id}/archive|restore`, `PUT /products/{id}/image`, `GET /products/{id}/image`; product fields `name, description, type, sku, internal_ref, barcodes[], category_id, brand_id, unit_id, tax_category_id, tags[], attributes{}, parent_id, price, cost, min_price, max_price, track_stock, unavailable_branch_ids[], components[{product_id, quantity, group}]`. Permission `costs.view`.
- [ ] Tests: CRUD and audit; duplicate SKU/barcode 409, same in another business allowed; search by name, SKU, barcode; variant of a variant refused; price outside min/max refused; bundle cannot contain itself or a bundle; cost hidden without `costs.view`; foreign IDs 404; image type and size checked. TDD, commit.

### Task 4: Price lists and CSV
**Files:** `app/catalog/{pricing,csvio}.py`, migration 0011, `tests/test_pricing_csv.py`
**Produces:** `/price-lists` (name, branch_id, customer_group, starts_at, ends_at), `PUT /price-lists/{id}/prices [{product_id, min_quantity, price}]`; `pricing.price_for(db, product, *, branch_id=None, customer_group=None, quantity=1, at=None) -> Decimal`; `GET /products/{id}/price?...`, `GET /products/{id}/price-history`; `GET /products/export`, `POST /products/import {csv, dry_run}`.
- [ ] Tests: customer group beats branch beats general beats product price; expired and future lists ignored; quantity tiers; history; bad row imports nothing and reports row numbers; export neutralises spreadsheet formulas and omits cost without permission. TDD, commit.

### Task 5: Stock ledger
**Files:** `app/stock/{models,service,router}.py`, migration 0012, `tests/test_stock.py`
**Produces:** `POST /stock/movements {product_id, warehouse_id, kind: receive|adjust|damage|write_off, quantity, reason}`, `GET /stock/balances?warehouse_id=`, `GET /stock/movements`; `stock.record(db, tenant_id, actor_id, product_id, warehouse_id, kind, quantity, reason, source=None, allow_negative=False)`; setting `inventory.allow_negative`.
- [ ] Tests: balances sum movements; refuses going below zero unless allowed; concurrent withdrawals; no update or delete as `pos_app`; warehouse scope respected; services and untracked products refused; signup gives the main branch a warehouse. TDD, commit.

### Task 6: Screens
**Files:** `web/src/app/(app)/{products,prices,taxes,stock}/`, `web/e2e/catalog.spec.ts`
- [ ] Browser test: set up a tax, add a product with barcode, find it by barcode, add a price list, receive stock, see the balance, import a CSV; accessibility and phone width. Watch fail, implement, pass, commit.
