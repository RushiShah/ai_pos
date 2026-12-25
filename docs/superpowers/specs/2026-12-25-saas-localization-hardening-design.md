# Subscriptions, platform administration, country packs and hardening (PRD §24, §22, §27, §20)

Written without review rounds, on the instruction to proceed on recommended choices. Choices are listed so they can be changed.

## 9A Subscriptions
- Three plans (Starter, Growth, Business) in a platform-wide `plans` table; the platform operator edits prices and limits.
  Prices are in USD by default; the figures are placeholders for the client to set.
- A new business gets a 14 day trial with Business limits. Then a 7 day grace period, then "lapsed".
- Limits: branches, users, registers, storage of images, modules, assistant questions a month.
- A limit or a lapse stops *adding* things (and the assistant). It never stops a till: a sale is always recorded.
- Monthly or annual; upgrade prorated; downgrade refused while usage is above the new plan; cancel at period end.
- Charges go through a simulated provider. A payment reference containing "decline" fails.

## 9B Platform administration
- Operator accounts are separate from business accounts, made from the command line, with their own session cookie.
- Tenant directory with plan, status and usage; suspend and resume; plans; feature flags; platform health; operator audit.
- An operator sees a business's figures only while the owner has granted support access (at most 72 hours), read only,
  and each look is written to that business's audit log.
- Closed businesses can be purged from the command line 30 days after closing.

## 9C Country packs and languages
- A pack sets up tax categories, the tax number label, the invoice title and whether prices include tax, for India, the
  United States, the United Kingdom, the UAE, Canada, Australia and Kenya. Each says it needs a local specialist's check.
- Languages: English, Spanish, French, Hindi and Arabic (right to left) for the menu, the till and receipts.
  Back-office screens stay English. Translations need a native speaker's review.

## 9D Hardening
- Security headers, request IDs, structured logs, readiness and metrics endpoints, request size limit.
- Offline limits for tills (longest time, most sales) are already enforced from the sales path work.
- Production container files, backup and restore scripts (restore tested), deployment, recovery and security notes,
  dependency audit in CI, a measured performance check.

## Not done
Statutory e-invoicing, e-way bills and Making Tax Digital filing need government or provider accounts and are not built.
No external penetration test has been done.
