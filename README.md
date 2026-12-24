# POS and business operations platform

Requirements: [requirements.md](requirements.md). Design: [docs/superpowers/specs](docs/superpowers/specs).

**Built so far: the foundation (piece 1 of 9) and stage 1 of piece 2: catalog, prices, taxes and stock.** There is no checkout yet.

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

