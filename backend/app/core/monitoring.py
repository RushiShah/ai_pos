"""Request counts for a monitoring system, and a short record of unexpected failures.

Counts are per process: with several workers, scrape each or let the monitoring system add them up.
"""
import json
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.core.ratelimit import _redis

requests: Counter = Counter()
seconds: Counter = Counter()
ERRORS, KEPT = "errors:recent", 200
APP = Path(__file__).resolve().parents[1]


def count(method: str, status: int, took: float) -> None:
    requests[method, status] += 1
    seconds[method, status] += took


def metrics() -> str:
    lines = ["# TYPE pos_requests_total counter", "# TYPE pos_request_seconds_sum counter"]
    for (method, status), n in sorted(requests.items()):
        labels = f'{{method="{method}",status="{status}"}}'
        lines += [f"pos_requests_total{labels} {n}", f"pos_request_seconds_sum{labels} {seconds[method, status]:.6f}"]
    return "\n".join(lines) + "\n"


def failed(error: BaseException, path: str, request_id: str) -> None:
    """Where it happened and what kind, never the message: messages can quote people's data."""
    mine = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).is_relative_to(APP)]
    where = f"{Path(mine[-1].filename).relative_to(APP).as_posix()}:{mine[-1].lineno}" if mine else ""
    entry = {"at": datetime.now(timezone.utc).isoformat(), "type": type(error).__name__, "path": path,
             "request_id": request_id, "where": where}
    try:
        _redis.lpush(ERRORS, json.dumps(entry))
        _redis.ltrim(ERRORS, 0, KEPT - 1)
    except Exception:  # recording a failure must not cause another
        pass


def recent(limit: int = 20) -> list[dict]:
    return [json.loads(x) for x in _redis.lrange(ERRORS, 0, limit - 1)]
