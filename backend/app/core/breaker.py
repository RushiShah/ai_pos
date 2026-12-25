"""Stop calling something that keeps failing, and try again after a pause."""
from app.core.ratelimit import _redis

THRESHOLD, PAUSE_SECONDS = 5, 300


def allow(name: str) -> bool:
    return not _redis.exists(f"breaker:open:{name}")


def record(name: str, ok: bool) -> None:
    if ok:
        reset(name)
        return
    failures = _redis.incr(f"breaker:failures:{name}")
    _redis.expire(f"breaker:failures:{name}", 86400)
    if failures >= THRESHOLD:  # the count is kept, so one more failure after the pause opens it again
        _redis.set(f"breaker:open:{name}", 1, ex=PAUSE_SECONDS)


def reset(name: str) -> None:
    _redis.delete(f"breaker:failures:{name}", f"breaker:open:{name}")
