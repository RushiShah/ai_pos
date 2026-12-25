# Deployment and operations

## Install on one server

1. Install Docker with Compose. Copy `.env.example` to `.env` and fill in every value.
2. `docker compose -f docker-compose.prod.yml up -d --build`
3. Put a TLS proxy (Caddy, nginx or a cloud load balancer) in front of `127.0.0.1:3000`. The proxy must set
   `X-Forwarded-For` itself, replacing anything a visitor sends.
4. Make an operator account: `docker compose -f docker-compose.prod.yml exec api python -m app.platform.cli admin you@example.com`,
   then sign in at `/platform`.

`APP_ENV=staging` allows the simulated payment, tax, email and SMS providers. `APP_ENV=production` refuses to start
while payments or tax are simulated. Email and SMS have no real adapter yet: password reset and invitations will not
reach anyone until one is added in `backend/app/providers/`.

## Watching it

| What | Where |
|---|---|
| Ready to serve | `GET /api/v1/ready` (503 until the database and Redis answer) |
| Request log | One JSON line per request from the `api` service, with a request ID also returned as `X-Request-ID` |
| Backlogs | Platform console, Health: webhooks waiting, messages failed |
| Jobs | `docker compose logs jobs` |

Alert on: readiness failing, a rise in 5xx lines, webhook or message backlog growing, disk space, and a missed backup.
Metrics collection, distributed tracing and an exception monitoring service are not set up; the logs above are what
such a service would read.

## Backup and recovery

- `scripts/backup.sh /var/backups/pos` daily (cron), then copy off the server. It holds the database and uploaded files.
- Practise a restore: `scripts/restore.sh <folder> pos_restore_check` and compare a few figures.
- To recover: install as above on a new server, stop `api` and `jobs`, `scripts/restore.sh <folder> pos`, start them.
- With a daily backup, up to a day of work can be lost. For less, turn on PostgreSQL point-in-time recovery or use a
  managed database. Tills keep their unsent sales and send them again once the server is back.

## Upgrading

Back up, pull the new code, `docker compose -f docker-compose.prod.yml up -d --build`. The `migrate` service applies
database changes before the API starts.

## Growing

The API holds no state between requests, so run more `api` containers behind the proxy. Uploaded files are on a shared
volume: move them to object storage before using more than one server (`backend/app/providers/storage.py`). Run exactly
one `jobs` container. `TENANT_REQUESTS_PER_MINUTE` (default 3000) stops one business crowding out the rest.
Reports are computed on request from sale records; if they slow down with years of data, add summary tables or a read
replica.

## Speed

`cd backend; python perf_check.py 10000 1000` (it empties the **test** database) measured on a developer laptop,
one user at a time, 10,000 products and 1,000 sales:

| Read | Median |
|---|---|
| Product search | 0.1 s |
| Till's first download | 1.6 s |
| Dashboard, 30 days | 0.8 s |
| Sales report, 30 days | 0.8 s |
| Demand forecast | 0.5 s |

No load test with many users at once has been done, and figures for years of sales are not measured.
