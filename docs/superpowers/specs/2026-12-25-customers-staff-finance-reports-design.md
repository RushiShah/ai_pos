# Piece 5: customers, promotions, staff, finance and reports

PRD §12-15 and §18. The user asked for no approval stops, so the choices below are mine; each can be changed.

## Stages

| Stage | Contents |
|---|---|
| 5A | Customer profiles, notes, consent, history, duplicates and merge, credit limits, loyalty, referrals, campaigns, promotions and coupons |
| 5B | Employee profiles, clock in/out with breaks, rota, commission, tips, payroll export |
| 5C | Expenses, cash and bank accounts, receivables and payables, profit and loss, journal export, period close, standard reports, dashboard, exports |

## 5A choices

- **Promotions are line discounts.** An order-level offer is split across its lines, so the tax engine, returns and
  invoices need no change. One pure engine in Python and one in TypeScript, kept equal by
  `shared/promotion-examples.json`, so offers work offline.
- **Order of application:** priority (lowest number first), then id. A non-stackable offer takes only untouched lines
  and nothing is applied to them afterwards. A line whose price the cashier changed gets no offer.
- **The server checks, never refuses.** It recomputes the offers; a difference is flagged `promotion_differs`, a used-up
  coupon `promotion_limit`. Verified offer discounts do not count towards the cashier's manual discount limit.
- **The sale explains itself:** it carries the name and amount of every offer on every line.
- **Loyalty points** are a ledger. They are earned when a sale is recorded and taken back on returns. Spending them
  turns them into store credit, which needs a connection; this reuses the one payment method that already prevents
  spending the same value twice.
- **Tiers** are set by spend in the last 365 days and multiply the earning rate.
- **Merging customers never rewrites sales.** The duplicate is archived and points at the survivor; history reads both,
  and credit and points are moved by ledger entries.
- **Credit limit:** the till stops a balance beyond the limit; a sale that arrives anyway is flagged.
- **Campaigns** go only to customers who opted in to that channel. Sending is simulated.
- **Memberships and subscriptions** are built with the gym module (piece 6). Gift cards already exist.

## 5B choices

- An employee is a profile on a user account (job title, employment status, pay reference, hourly rate).
- Clock in/out and breaks are events; a manager can correct a day with a reason, and the original stays.
- Commission rules: percentage of net line value, by product, category or everything, optionally per employee. The sale's
  cashier is credited unless the sale names a salesperson.
- Payroll is an export (CSV) of hours, commission and tips. No statutory payroll calculation is claimed.

## 5C choices

- Expenses have categories and an optional attachment (stored through the existing object storage, 5 MB).
- The books are a **journal derived from the records** (sales, returns, payments, purchases, expenses), with an account
  mapping per event type, exported as CSV. It is balanced by construction. It is not a second ledger that can drift.
- Closing a period stops new expenses and attendance corrections dated inside it. Till sales that arrive late are still
  recorded and reported in the next open period.
- Reports are a fixed catalogue with date, branch and grouping filters, saved views, drill-down to documents, CSV, XLSX
  and PDF export, comparison with the previous period, and scheduled email (simulated). The "custom report builder" is
  choosing a data set, grouping, measures and filters.
