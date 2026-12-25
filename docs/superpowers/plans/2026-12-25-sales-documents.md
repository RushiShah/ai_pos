# Customers, Till Approvals and Sales Documents Plan (sub-project 2, stage B, second slice)

**Goal:** Finish the sales path: customers, approvals at the till, sale fields, quick keys, cancel log, quotes, orders and invoices.

**Spec:** `docs/superpowers/specs/2026-12-24-sales-path-design.md` (stage 2B). Earlier constraints apply: money as decimal strings, sales never change, till totals equal server totals, nothing that happened is discarded, forced RLS on every new table.

## Choices made while planning (change any of these)
- A cashier may discount up to `pos.discount_limit_percent` (default 10) of the sale. More than that, or any price change, needs someone with `sales.approve` to enter their till PIN (works offline).
- The till caches at most 2000 newest customers: name, phone, price group, tax exemption. Nothing else.
- Quotes and orders are saved and fetched while online. A sale made from one keeps its quoted prices until it expires (`sales.quote_valid_days`, default 30).
- Sales orders (`sales.orders_enabled`) and invoices (`sales.invoices_enabled`) are off until switched on.
- An invoice is issued for a completed sale, numbered without gaps per legal entity. Unpaid and part-paid invoices wait for payments (sub-project 3).
- Quick keys are products ticked "Show as quick key".

## Review Focus
1. A discount or price change without approval is stored and flagged, never silently accepted.
2. A customer added at an offline till is created once, however often the sale is resent.
3. One quote cannot be turned into two sales without a flag.
4. Invoice numbers never repeat or skip, and a sale gets only one.
5. A tax-exempt or group-priced customer gets the same total on till and server.

## Tasks
- [ ] 1. Customers: `GET/POST /customers`, `PATCH /customers/{id}`, archive; duplicate phone 409. Sale payload `customer {id, name, phone}` links or creates; server prices by group and exemption. Migration 0014. `tests/test_customers.py`.
- [ ] 2. Approvals: line `override`, sale `approved_by`; flags `discount_not_permitted`, `override_not_permitted`. `tests/test_sales.py`.
- [ ] 3. Sale fields (`pos.sale_fields`), `products.quick_key`, `POST /pos/cancellations` (idempotent), `GET /cancellations`. `tests/test_till_extras.py`.
- [ ] 4. Documents: `POST/GET /pos/documents`, `GET /documents`, `POST /documents/{id}/cancel`; sale `document_id` converts once. `POST /sales/{id}/invoice`. `tests/test_documents.py`.
- [ ] 5. Till: customer picker, price override and approval dialog, sale fields, quick keys, cancel reason, quote/order save and load. Vitest for group prices and the discount limit.
- [ ] 6. Back office: Customers screen, Sales tabs (documents, cancellations), invoice button, sales settings card. Browser test through the whole flow.
- [ ] 7. Full run, self-review, README.
