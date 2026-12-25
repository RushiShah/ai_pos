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
| Backlogs | Platform console, Health: webhooks waiting, messages failed. Businesses see their own under Integrations |
| Unexpected failures | Platform console, Health: the last 20, with type, place in the code and request ID (never the message) |
| Metrics | `GET /api/v1/metrics` in Prometheus format, when `METRICS_TOKEN` is set. Counts are per API process |
| Tracing | A W3C `traceparent` header is honoured or started, returned, and logged as `trace_id` |
| Jobs | `docker compose logs jobs` |

Alert on: readiness failing, a rise in 5xx lines, webhook or message backlog growing, disk space, and a missed backup.
No collector, dashboard or alerting service is included, and no spans are exported: point your own at the metrics,
logs and trace IDs above.

## Backup and recovery

- `scripts/backup.sh /var/backups/pos` daily (cron), then copy off the server. It holds the database and uploaded files.
- Practise a restore: `scripts/restore.sh <folder> pos_restore_check` and compare a few figures.
- To recover: install as above on a new server, stop `api` and `jobs`, `scripts/restore.sh <folder> pos`, start them.
- With a daily backup, up to a day of work can be lost. For less, turn on PostgreSQL point-in-time recovery or use a
  managed database. Tills keep their unsent sales and send them again once the server is back.

## Recovery objectives and disaster plan

These are proposals for the business to agree, not measured guarantees.

| Setup | Data that may be lost (RPO) | Time to be back (RTO) |
|---|---|---|
| Daily backup copied off the server | up to 24 hours | 4 hours |
| Managed database with point-in-time recovery, files in S3 | 5 minutes | 1 hour |

| Disaster | What to do |
|---|---|
| Server lost | New server, install, restore the latest backup, point the address at it |
| Database damaged or data deleted | Stop `api` and `jobs`; restore to a new database; compare; switch over |
| Redis lost | Restart it. It holds only rate limits, pauses on failing receivers and the recent-failure list |
| Internet or server down during trading | Tills keep selling for cash and send the sales when it returns |
| Secrets exposed | Change database passwords and provider keys, revoke API keys and till devices, see SECURITY.md |

Rehearse a restore every quarter and write down how long it took.

## Upgrading

Back up, pull the new code, `docker compose -f docker-compose.prod.yml up -d --build`. The `migrate` service applies
database changes before the API starts.

## Growing

The API holds no state between requests, so run more `api` containers behind the proxy. Uploaded files are on a shared
volume: before using more than one server, set `S3_BUCKET` (and `S3_ENDPOINT` for a store other than AWS) and copy
the existing files across. The S3 path has been tested only against a stand-in, not a real service. Run exactly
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

`python scripts/load_test.py --tills 10 --sales 50` against a running **test** installation records sales from many
tills at once. On a developer laptop (Windows, 2 API processes, database in Docker): 500 recorded, none failed,
26 sales a second, half within 0.37 s and 95% within 0.56 s. A real server should be measured the same way.
Figures for years of sales are not measured.
