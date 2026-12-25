# POS and business operations platform

Requirements: [requirements.md](requirements.md). Design: [docs/superpowers/specs](docs/superpowers/specs).

**Built so far: the foundation (piece 1 of 9) and the sales path (piece 2):** catalog, prices, taxes, stock,
customers, a cash till that works offline, manager approval, quotes, sales orders, invoices and a cancel log.
Card payments, returns, shifts and hardware are piece 3 and not built yet.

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
3. Cashiers unlock with their PIN. F2 searches or scans, F9 takes cash.

Under **Settings → Sales** you set how much a cashier may discount without a manager (10% by default), extra
fields to ask on each sale, how long quoted prices hold, and whether sales orders and invoices are on.
Discounts above the limit and any price change need a manager's till PIN. Quotes and orders need a connection.
The server checks that the named approver may approve, but takes the till's word that the PIN was typed.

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
| Payments, tax filing | Not used yet | Later sub-projects |

## Before going live

- Set real database passwords; the ones in `docker/init.sql` are for development.
- Run behind a reverse proxy that **overwrites** `X-Forwarded-For`, and set uvicorn `--forwarded-allow-ips`
  to it. Otherwise sign-in rate limits and the IP allow-list see the wrong address.
- Set the public web address used in emailed links (`WEB_URL` in `backend/app/auth/recovery.py`).

## Platform operator

```powershell
.venv\Scripts\python -m app.tenants.cli suspend <tenant-id>
.venv\Scripts\python -m app.tenants.cli resume <tenant-id>
```

