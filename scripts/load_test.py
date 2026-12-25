"""Many tills selling at once against a running server. Standard library only.

    python scripts/load_test.py [--url http://127.0.0.1:8000] [--tills 10] [--sales 50]

It signs up a throwaway business and leaves it behind, so point it at a test installation, never a live one.
"""
import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from http.cookiejar import CookieJar

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--tills", type=int, default=10)
parser.add_argument("--sales", type=int, default=50, help="per till")
args = parser.parse_args()
BASE = args.url.rstrip("/") + "/api/v1"

opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def call(path, body=None, headers=None):
    request = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    with opener.open(request, timeout=60) as response:
        return json.loads(response.read() or b"null")


password = uuid.uuid4().hex
owner = call("/auth/signup", {"business_name": "Load test", "owner_name": "Load", "password": password,
                              "email": f"load-{uuid.uuid4().hex[:12]}@example.com", "country": "KE",
                              "currency": "KES", "locale": "en-KE", "timezone": "Africa/Nairobi",
                              "business_type": "retail"})
csrf = {"X-CSRF-Token": owner["csrf_token"]}
branch = call("/branches")[0]["id"]
register = call("/registers", {"branch_id": branch, "name": "Load", "code": "L1"}, csrf)
item = call("/products", {"name": "Item", "price": "100", "track_stock": False}, csrf)
tills = [call("/pos/devices", {"register_id": register["id"], "name": f"Till {n}"}, csrf)["token"]
         for n in range(args.tills)]

took, failures, lock = [], [], threading.Lock()


def sell(till, token):
    for n in range(args.sales):
        body = {"id": str(uuid.uuid4()), "number": f"L1-{till}-{n}-{uuid.uuid4().hex[:6]}",
                "cashier_id": owner["user"]["id"], "sold_at": datetime.now(timezone.utc).isoformat(),
                "currency": "KES", "tendered": "100.00",
                "lines": [{"product_id": item["id"], "name": "Item", "sku": item["sku"], "quantity": "1",
                           "unit_price": item["price"], "discount": "0", "components": [], "choices": []}],
                "options": {"inclusive": False, "rounding": "half_up", "level": "line", "minor_units": 2,
                            "cash_step": "0"},
                "totals": {"net": "100.00", "taxes": {}, "total": "100.00", "payable": "100.00"}}
        started = time.perf_counter()
        try:
            call("/pos/sales", body, {"X-Device-Token": token})
        except urllib.error.URLError as error:
            with lock:
                failures.append(str(error))
        else:
            with lock:
                took.append((time.perf_counter() - started) * 1000)


threads = [threading.Thread(target=sell, args=(n, token)) for n, token in enumerate(tills)]
started = time.perf_counter()
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
elapsed = time.perf_counter() - started

print(f"{args.tills} tills, {args.sales} sales each: {len(took)} recorded, {len(failures)} failed")
if took:
    cuts = statistics.quantiles(took, n=20) if len(took) > 1 else took * 19
    print(f"{len(took) / elapsed:.0f} sales a second; half within {statistics.median(took):.0f} ms, "
          f"95% within {cuts[18]:.0f} ms, slowest {max(took):.0f} ms")
for message in sorted(set(failures))[:5]:
    print("failure:", message)
