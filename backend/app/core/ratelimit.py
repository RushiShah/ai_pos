import redis

from app.core.config import settings
from app.core.errors import AppError

_redis = redis.Redis.from_url(settings.redis_url)


def hit(key: str, limit: int, window_seconds: int = 900, code: str = "rate_limited") -> None:
    """Count one attempt; raise 429 once more than `limit` happen in the window."""
    pipe = _redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, window_seconds, nx=True)
    count, _ = pipe.execute()
    if count > limit:
        raise AppError(429, code, "Too many attempts. Try again later.")


def ping() -> None:
    _redis.ping()


def clear(key: str) -> None:
    _redis.delete(key)
