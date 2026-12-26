# POS and business operations platform

Requirements: [requirements.md](requirements.md). Design: [docs/superpowers/specs](docs/superpowers/specs).

A point of sale and business operations platform for any country and currency: a till that works offline, stock and
purchasing, customers and loyalty, staff, finance and reports, industry modules, online orders, an API,
subscriptions and an operator console. Outside services and devices are **simulated**; see
[What is simulated](#what-is-simulated). Each screen can switch to a **Dark theme** from the top bar. [docs/PRD-GAPS.md](docs/PRD-GAPS.md) says what was checked against the
requirements and what still needs people or real accounts.

## Run it (Windows PowerShell)

Needs Docker, Python 3.13 and Node 24.

```powershell
docker compose up -d --wait

cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
$env:APP_ENV = "development"
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn --factory app.main:create_app --port 8000

# second terminal
cd web
npm ci
npm run dev
```

Open http://localhost:3000/signup.

`APP_ENV` defaults to `production`, which refuses to start with simulated payment or tax providers.

## Using the till

1. Add a register under **Organisation**, and have each cashier set a till PIN under **My security**.
2. Open `/pos` while signed in as someone who may manage devices, and pick the register. That person is then signed out.
3. Cashiers unlock with their PIN. F2 searches or scans, F9 takes payment.

Under **Settings → Sales** you set how much a cashier may discount without a manager (10% by default), extra
fields to ask on each sale, how long quoted prices hold, and whether sales orders and invoices are on.
Discounts above the limit and any price change need a manager's till PIN. Quotes and orders need a connection.
The server checks that the named approver may approve, but takes the till's word that the PIN was typed.

## Payments

Under **Settings** choose the methods each branch takes (cash and card to begin with), which of them need a
reference, and each method's fee in percent. A sale can be split between methods.

- **Card (shop's own machine)** and other outside methods are recorded as the cashier says; nothing is checked.
- **Card terminal (simulated)**, **gift card** and **customer credit** are confirmed by the server before the sale.
- **Without a connection the till takes cash only.**
- A named customer can pay part now and the rest later; a cashier who may not approve needs a manager's PIN.
  Take the rest under **Unpaid sales** on the till, or on the sale under **Sales**.
- Sales orders can take a deposit, which is refunded if the order is cancelled from the till.
- **Sales → Payments** totals what was received by method, with fees.

## Shifts and cash

- The till asks for the opening float before the first sale (**Settings → Shifts** turns this off).
- **Shift** on the till records cash in, cash out, paid in, paid out and opening the drawer without a sale,
  shows the interim report, and closes the shift with the counted cash. All of it works without a connection.
- By default cashiers count before seeing what should be there.
- **Shifts** in the back office shows each closing report. Someone who may approve shifts signs it off; a
  difference needs an explanation. They can also close a shift whose till is lost or broken.
- A sale that arrives after its shift closed is added, and the report shows both expected figures.

## Returns, refunds and exchanges

- **Returns** on the till finds a sale by receipt number, customer or phone, and needs a connection.
- Goods go back to stock, to a quarantine store, are written off as damaged, or leave stock alone.
- The refund is worked out from what was actually paid for those lines, and goes back the way it was paid.
  Customer credit or a gift card can be given instead.
- A manager's PIN is needed past the return window, to send money back another way, or when a cashier without
  the refund permission goes over their limit (**Settings → Returns**).
- To exchange, put the new goods in the basket, then open **Returns** and use the refund towards it.
- A product can be marked as not returnable. Cancelling an order with a deposit refunds it.

## Customers, loyalty and offers

- **Customers** hold contacts, addresses, birthday, price group, credit limit, marketing consent, notes and feedback,
  and their purchase history. *Find duplicates* merges records without rewriting past sales.
- **Loyalty** (Settings): points per unit spent, the value of a point, tiers by yearly spend, a referral bonus.
  Points are turned into store credit, on the till or in the back office, and taken back when goods are returned.
- **Promotions**: percent or amount off, buy some get some, a set for one price, with product, category, branch,
  channel, group, day, time, quantity and value conditions, coupon codes and usage limits. Offers work offline,
  each is named on the sale, and the server checks them.
- **Campaigns** send a message (simulated) to customers who agreed to that channel.

## Staff

- **Clock in and out**, with breaks, from the Home page or the till (works offline). Managers see timesheets, fix a
  day with a reason (the original stays), and plan the rota.
- **Commission** rules by everything, category, product or person; the most specific wins. It is worked out on the
  value before tax when the sale happens, credited to the *Sold by* person, and taken back on returns.
- **Tips** are recorded on the till for a person. **Payroll** is a CSV of hours, base pay at the hourly rate,
  commission and tips. No statutory payroll is calculated.

## Finance, reports and dashboard

- **Expenses** with categories, tax and an attached receipt. A mistake is reversed, never edited.
- **Cash and bank accounts**, transfers, and **settlement checks** (what was taken against what arrived).
- **Books**: a journal built from sales, payments, returns, purchases and expenses, balanced, exported as CSV for your
  accounting system; account names are set with `finance.accounts`. Closing a period stops backdated entries.
- **Reports** with grouping, drill-down, comparison, saved views, CSV and Excel export, and print or save as PDF.
  Profit and margin are estimates from recorded costs.
- **Dashboard** on Home: headline figures against the period before, sales by day and best sellers.
- **Scheduled reports** are sent by `python -m app.jobs` (simulated email). Run it once a day, for example with
  Windows Task Scheduler or cron:

```powershell
cd backend; .venv\Scripts\python -m app.jobs
```

## Industry modules

Turn them on under **Modules**. Module screens need a connection; selling at the till still works offline.
A module never takes money itself: it raises a bill that waits at the till under **Quotes and orders**.

**Restaurant.** Set up tables, kitchen stations and choices under **Restaurant > Setup**. Open a table, add
dishes, send them to the **Kitchen** screen, then bill the whole order or only some lines. Orders can be split,
merged and moved. Voiding a dish already sent needs the void permission; giving one free needs approval.
A recipe is a product of type kit, so selling the dish takes its ingredients from stock, and the
**Menu margin** report shows each dish's ingredient cost. The delivery partner is simulated.

**Salon, spa and appointments.** Set how long each service takes, who performs it and any deposit, then book
in the diary. Staff and rooms cannot be double booked. Completing a visit raises its bill; a late
cancellation or no-show turns a paid deposit into a fee (notice period: setting `salon.cancel_hours`).
Packages are counted from what the customer has bought.

**Memberships.** Make plans, sign members up and check them in by code or phone number. A renewal raises a
bill to pay at the till; there is no automatic card charging. The door controller is simulated.

**Repairs.** Take in a job, record the diagnosis and estimate, note the customer's approval, then mark it
ready, which raises the bill. It cannot be handed over until paid. A serial under warranty is pointed out.

**Retail.** Print shelf labels under **Shelf labels**. The till reads barcodes printed by a shop scale:
13 digits of prefix (`retail.weight_prefix`, default 21, or `retail.price_prefix`, default 20), a 5-digit
item code matching the product's SKU or internal reference, then grams or price. The live scale is simulated.

**Pharmacy.** Mark restricted items; the till asks for the age or prescription check, and a manager's
approval where the cashier may not confirm it. Recalling a batch moves it to quarantine and stops it being
picked. These records do not by themselves satisfy any country's pharmacy law.

**Wholesale.** Trade orders with minimum quantities, delivery in parts with back orders and delivery notes,
pasted order import, payment terms and customer statements. Trade prices are price lists for the customer's
group.

**Hospitality.** Room types charged by the night, rooms, bookings, check-in, extra charges, check-out to one bill,
and housekeeping state.

**Self-checkout.** **Self-checkout** on an unlocked till hides staff controls and takes no cash, discounts or price
changes; **Staff** asks for a PIN again. Restricted and serial-numbered items call for a member of staff.

**Consignment.** On a supplier, mark goods of theirs you hold; settle to raise an invoice for what sold.

**Connections** (all simulated). A delivery app or online store sends in orders and is told how each one progresses;
a store can be sent prices and stock; a courier books parcels and reports tracking; accounting software receives
each journal entry once, under its own account names; a payroll service returns payslips (gross pay only, not a
statutory calculation). Set any of them to **Not answering** to rehearse a failure and try again.

**Own pages for customers and suppliers.** **Make a private link** on a wholesale customer or a supplier. The
customer sees their prices, orders and statement; the supplier sees open purchase orders and can give a date.

Appointment and membership reminders go out when the daily job runs: `.venv\Scripts\python -m app.jobs`.

## Online orders, notifications and other systems

**Online orders.** Add a sales channel, then watch its orders under **Online orders**: stock is reserved, the
order is picked, then collected, shipped or delivered. A paid order is recorded as a sale on an "Online"
register. A channel can use a customer group's price list. Cancelling a paid order records the refund.

**Notifications.** Staff are told in the app (and by email if they choose) about new orders, approvals, low
stock, expiring batches and drawers that do not balance. Customer message wording can be changed, so it can be
in your customers' language. Every message and its delivery status is listed.

**API and webhooks.** Under **Integrations**, create a key with only the access a system needs; a test key
reserves nothing and takes no money. Send the key as `Authorization: Bearer <key>`. Endpoints are listed at `/api/v1/docs`
under `/public`; give orders an `external_id` so a resend is not a second order. Webhooks are signed:
`X-Signature: t=<time>,v1=<HMAC-SHA256 of "<time>.<body>" with the signing secret>`, retried with growing gaps.

**Keep the jobs process running** so webhooks, message retries, reminders and stock warnings go out:

```powershell
cd backend; .venv\Scripts\python -m app.jobs --every 60
```

## Assistant

Ask about sales, margin, stock and customers; every answer names its period and source report and follows the
asker's permissions. It also forecasts demand, points out unusual refunds, discounts, cash differences and
stock changes (to look into, not proof of anything), suggests what sells together, and drafts campaign wording,
messages, descriptions and supplier invoice lines. A price change or purchase order it prepares is previewed and
happens only when someone allowed to do it approves it.

The language model is **simulated**: it matches question wording to a fixed set of reports. A real provider
plugs into `backend/app/ai/provider.py`; it is only given the question, never your records.

## Plans, countries and languages

**Plans.** A new business has a 14 day trial, then 7 days of grace. Plans limit branches, users, registers,
modules, image storage and assistant questions. Reaching a limit or lapsing only stops *adding* things: tills keep
selling. Charges are **simulated** and the prices are placeholders: set yours in the platform console.

**Countries.** Under **Taxes**, a country pack sets up tax categories, the tax number label, the invoice title and
whether prices include tax, for India, the United States, the United Kingdom, the UAE, Canada, Australia and
Kenya. Any other country is set up by hand. Have a local specialist check the rates. India e-invoices and e-way
bills, and the UK VAT return, are under **Taxes**: **simulated**, and nothing is sent to any authority.
Invoices lay out addresses the way the country writes them. Customer messages have wording in English, Spanish,
French, Hindi and Arabic, chosen per customer.

**Languages.** The menu, the till and receipts are available in English, Spanish, French, Hindi and Arabic (right
to left). Other screens are English. Have a native speaker check the translations.

## Inventory

**Stock** shows on hand, reserved by orders, available and incoming for each warehouse, with reorder points and
suggested order quantities. Transfers are requested, dispatched and received; counts can be blind and are
posted once approved. Products can be tracked by batch and expiry (picked first-expiry-first-out, traceable to
the customers who received them) or by serial number (entered at receipt and at the till). Stock is valued by
weighted average cost, first in, first out, or the actual cost of each serial number.

## Purchasing

**Purchasing** holds suppliers with their terms and prices, purchase orders that need approval (or are built
from what is low), goods receipts in part or full, supplier invoices matched against the order and what
arrived, returns to suppliers, payments, balances and supplier performance.

## Printing and devices

**Devices** sets up printers, a cash drawer, customer display, scale and others on a register, with a test button,
errors and retry. They are simulated except the customer display ([docs/DEVICES.md](docs/DEVICES.md)).

Receipts, credit notes, invoices and reports print through the browser, to any printer the device knows. A
barcode scanner that types like a keyboard works without setup. Direct drawer, terminal and scale control need the
client's chosen devices.

Offline use needs the production build (`npm run build; npm start`) and either `localhost` or HTTPS.
A till stops selling after 72 hours offline or 500 unsent sales (`pos.offline_max_hours`, `pos.offline_max_sales`).
Sales the server disagrees with are kept and listed under **Sales → Needs review**.

Someone who steals a till and can read its storage could work out a PIN by trial. Archive the device under
**Organisation → Devices** to switch it off, and have its cashiers change their PINs.

## Tests

```powershell
cd backend; .venv\Scripts\python -m pytest -q
cd web; npm test; npm run typecheck; npm run build; npx playwright install chromium; npm run e2e
```

Stop your dev servers before `npm run e2e`; it starts its own on ports 8000 and 3000.
On Windows, run web commands from a path with an upper-case drive letter (`D:\...`), or Vitest fails to load.

## What is simulated

| Service | Now | For real use |
|---|---|---|
| Email, SMS | Stored and readable at `/api/v1/dev/outbox` (development only) | Provider account and adapter |
| Single sign-on | Off. `SSO_MOCK=1` adds a marked button to the sign-in page, a stand-in that signs in any email **without a password** | Identity provider |
| Card terminal | Approves, declines or loses its reply as you choose on screen | Payment provider account and adapter |
| Subscription charges | Always succeed unless the reference contains "decline" | Payment provider with recurring billing |
| Delivery partner, shipping carrier | A made-up name and tracking number | Courier account and adapter |
| Assistant | Matches the question's wording to fixed reports; drafts from patterns | Language model adapter |
| Weighing scale, door controller | A button on screen | Device integration |
| Government tax filing | India e-invoice and e-way bill, UK VAT return: made-up references, refused in production | Accredited provider per country |
| Printers, cash drawer, label printer, RFID | Jobs that succeed or fail as you choose on **Devices** | Drivers or a local print agent |
| Push notifications | Stored like email and SMS | Push service and device registration |
| Delivery apps, online stores, couriers, accounting and payroll services | **Connections**: made-up orders, tracking and receipts; refused in production | A connector per chosen provider |
| Virus scanning | Refuses programs and the industry test virus only | A real scanner |

## Before going live

Read [the deployment notes](docs/DEPLOYMENT.md).

- Set real database passwords; the ones in `docker/init.sql` are for development.
- Run behind a reverse proxy that **overwrites** `X-Forwarded-For`, and set uvicorn `--forwarded-allow-ips`
  to it. Otherwise sign-in rate limits and the IP allow-list see the wrong address.
- Set `WEB_URL` to the public web address used in emailed links.

## Platform operator

Operator accounts are separate from business accounts and are made on the server:

```powershell
cd backend; .venv\Scripts\python -m app.platform.cli admin you@example.com
```

Sign in at `/platform` to see businesses and their plan and usage, suspend or resume them, set prices and limits,
switch features off, check health and read the operator log. The operator sees nothing of a business's records
unless its owner allows support access, and then only a summary of activity, which is logged for the owner.
`python -m app.platform.cli purge <tenant-id>` erases a business 30 days after its owner closed it.

## More

[Deployment and operations](docs/DEPLOYMENT.md) · [Security and privacy](docs/SECURITY.md) ·
[Architecture](docs/ARCHITECTURE.md) · [API guide](docs/API.md) · [Devices](docs/DEVICES.md)
