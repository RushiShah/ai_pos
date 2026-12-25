"""How fast the busiest reads are with a fair amount of data. Empties the TEST database first.

    python perf_check.py [products] [sales]
"""
import os
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("APP_ENV", "test")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL",
                                            "postgresql+psycopg://pos_app:pos_app_dev@127.0.0.1:5439/pos_test")
os.environ["OWNER_DATABASE_URL"] = os.environ.get("TEST_OWNER_DATABASE_URL",
                                                  "postgresql+psycopg://pos_owner:pos_owner_dev@127.0.0.1:5439/pos_test")
os.environ["REDIS_URL"] = "redis://127.0.0.1:6380/15"

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

PRODUCTS = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
SALES = int(sys.argv[2]) if len(sys.argv) > 2 else 1_000

owner_engine = create_engine(os.environ["OWNER_DATABASE_URL"])
with owner_engine.begin() as c:
    c.execute(text("DROP SCHEMA public CASCADE"))
    c.execute(text("CREATE SCHEMA public"))
    c.execute(text("GRANT USAGE ON SCHEMA public TO pos_app"))
config = Config("alembic.ini")
command.upgrade(config, "head")

from app.main import create_app  # noqa: E402  (after the database addresses are set)
from tests.conftest import signup_body  # noqa: E402
from tests.pos_helpers import API, enrol, product, sale, set_till_pin, submit  # noqa: E402

app = create_app()
import logging  # noqa: E402

logging.disable(logging.INFO)
owner = TestClient(app)
body = owner.post(f"{API}/auth/signup", json=signup_body("perf@example.com")).json()
owner.headers["X-CSRF-Token"] = body["csrf_token"]
owner.user, owner.tenant = body["user"], body["tenant"]
set_till_pin(owner)
till = enrol(owner, app)
item = product(owner, "Best seller")

with owner_engine.begin() as c:
    c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": owner.tenant["id"]})
    # copies of one real product, so every column is as the application writes it
    columns = c.execute(text("SELECT string_agg(column_name, ', ') FROM information_schema.columns WHERE "
                             "table_name = 'products' AND column_name NOT IN ('id', 'name', 'sku')")).scalar()
    c.execute(text(f"INSERT INTO products (id, name, sku, {columns}) SELECT gen_random_uuid(), 'Item ' || n, "
                   f"'SKU' || n, {columns} FROM products, generate_series(1, :n) n WHERE products.id = :id"),
              {"n": PRODUCTS, "id": item["id"]})
started = time.monotonic()
for n in range(SALES):
    at = (datetime.now(timezone.utc) - timedelta(days=n % 30)).isoformat()
    assert submit(till, sale(till, owner, item, sold_at=at)).status_code == 200
print(f"{PRODUCTS} products; {SALES} sales recorded at {(time.monotonic() - started) * 1000 / SALES:.0f} ms each")

today = date.today()
period = f"start={today - timedelta(days=30)}&end={today}"
for name, client, path in [
    ("product search", owner, f"/products?search=Item 99&limit=50"),
    ("till download", till, "/pos/bootstrap"),
    ("dashboard, 30 days", owner, f"/dashboard?{period}"),
    ("sales report, 30 days", owner, f"/reports/sales?{period}"),
    ("demand forecast", owner, "/ai/forecast?days=14"),
]:
    times = []
    for _ in range(5):
        begun = time.monotonic()
        r = client.get(f"{API}{path}")
        assert r.status_code == 200, r.text
        times.append((time.monotonic() - begun) * 1000)
    print(f"{name:24} median {statistics.median(times):7.0f} ms")
