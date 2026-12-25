# How it is put together

A modular monolith: one FastAPI service (`backend/app/<area>`), one Next.js web app (`web`), PostgreSQL and Redis,
plus a jobs process for work on a timer.

| Decision | Why |
|---|---|
| One database, row-level security per business | Simple to run; isolation enforced by the database, not only by code |
| Money as `numeric(19,4)`, sent as text | No floating-point rounding |
| UUIDv7 ids made where the record is made | An offline till can create records without asking the server |
| Tills record, the server never refuses a sale | A sale that happened must not be lost; problems are flagged for review |
| Stock, payments and audit are append-only | History can be explained and nothing is silently overwritten |
| Industry modules raise a bill; only the till takes money | One place for payment, receipts and cash control |
| Webhooks queued in the same transaction as their cause | Nothing is announced that was rolled back |
| The language model only chooses among read-only reports | Text in the data cannot make it act; it never sees records |
| Providers behind small interfaces (`app/providers`, `app/ai/provider.py`) | Simulations can be swapped for real services |

Decision records are in [adr/](adr/). Design notes for each stage are in `docs/superpowers/specs/`. The API describes itself at `/api/v1/docs`.
