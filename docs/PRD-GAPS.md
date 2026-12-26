# Requirements check: what is left

Checked on 2026-12-25 against `requirements.md`, section by section, by comparing it with the code's routes, tables,
settings and screens. Anything not listed here was found in the code. "Found" means the feature exists and is covered
by the test suite in general; it was not re-tested by hand line by line.

Outside services are simulated wherever no account or key exists. A batch is done when its tests pass.

## Batch 1: reports, records and money rules (built)

| PRD | Gap |
| --- | --- |
| §10.2 | Inventory ageing report |
| §11 | Supplier performance across suppliers, with overdue orders (one supplier's figures exist) |
| §14 | Commission by sales target |
| §8.1 | Configurable receipt and invoice numbering |
| §22.2 | Reverse charge; tax that depends on the customer's state (CGST/SGST or IGST) |
| §18.2 | Choose table columns (reports already print to PDF) |
| §7.1 | Product attachments |
| §27.4, §24.2 | One customer's data: export it, erase it |
| §25 | Import and export of customers and suppliers |

## Batch 2: industry modules (built)

| PRD | Gap |
| --- | --- |
| §3.2, §2.1 | Hospitality: rooms, bookings, check-in and check-out, guest folio, room charges, housekeeping |
| §16.1 | Self-checkout |
| §16.5 | Wholesale customer portal |
| §10.3 | Consignment stock; specific-identification costing for serial items |

## Batch 3: hardware layer (simulated devices; built, see DEVICES.md)

| PRD | Gap |
| --- | --- |
| §21 | Devices per register: printer, kitchen printer, label printer, cash drawer, customer display, payment terminal, scale, RFID reader |
| §21 | Setup and test screen, connection status, errors and retry |
| §21 | Receipt and kitchen printer templates and routing |
| §9 | Cash drawer opening rules |
| §21 | Device matrix and platform limits document |

## Batch 4: government tax, messages and languages (built)

| PRD | Gap |
| --- | --- |
| §22.2, §22.3 | Government adapters, simulated: India e-invoice and e-way bill, UK VAT return (Making Tax Digital) |
| §22.1 | Invoice templates and address formats by country |
| §23 | Message templates per language; push notifications (simulated) |
| §6 | Passwordless sign-in by emailed link (optional in the PRD) |
| §2.2 | Supplier portal (optional in the PRD) |

## Batch 5: running it (built)

| PRD | Gap |
| --- | --- |
| §24.1 | Alerts before a plan limit or a failed payment; side-by-side plan comparison |
| §24.2 | Support tickets; global and provider settings in the operator console |
| §25 | Idempotency keys on the public API; API usage figures; developer guide with examples |
| §27.3 | Dead-letter list and circuit breaker for outside calls; recovery objectives and disaster plan |
| §27.4 | Upload scanning (simulated scanner); incident response and privacy documents |
| §27.5 | Metrics endpoint, request tracing, error tracking; architecture decision records |
| §28.3 | Object storage (S3-compatible) behind the existing storage interface |
| §29.1 | Load test script |

## Added afterwards (built)

| PRD | What |
| --- | --- |
| §4.2 | Dark theme for each of the three brand presets, chosen per device; printing stays light |
| §16.2, §17 | Delivery app and online store or marketplace connectors: orders in, progress back, prices and stock out (simulated) |
| §17 | Courier booking, label and tracking (simulated) |
| §15 | Journal entries sent to accounting software, each once, with account mapping (simulated) |
| §14 | Payroll service: hours, commission and tips out, gross payslips back (simulated; not statutory payroll) |

The connectors were missed by the first check and added afterwards. CRM, marketing and ERP links (§25, listed only as
potential) have no connector: CSV import and export and the API serve until a product is named.

## Not buildable here, even simulated

These need people or real accounts and stay open:

- Specialist validation of each country's tax rules (§22.3) and native-speaker review of translations.
- Penetration test (§27.4) and independent code review.
- Testing against real printers, scales and terminals (§29.1).
- Acceptance by the product owner (§32).
- Real payment, tax, email, SMS, sign-in and AI providers.

## Deliberately not built

- Statutory payroll (§14 allows integrations instead; payroll export exists).
- Native mobile app (§28.1: only "if required").
- Offline use of back-office module screens (§20 requires an offline till, which exists).
