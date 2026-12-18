"""Rate limiting: sliding window in memory, or a fixed window in Redis when REDIS_URL is reachable.

In-memory limits are per worker process, so with N gunicorn workers the real limit is up to N x the
configured number. Use Redis in production for an exact shared limit (see deploy/README).
"""
import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from app.core.config import get_settings

log = logging.getLogger("ratelimit")


class MemoryBackend:
    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: int) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(q[0] + window - now) + 1)
            q.append(now)
            if len(self._hits) > 50_000:  # crude bound on memory from many distinct keys
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    self._hits.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisBackend:
    def __init__(self, client):
        self.r = client

    def hit(self, key: str, limit: int, window: int) -> tuple[bool, int]:
        bucket = int(time.time() // window)
        k = f"rl:{key}:{bucket}"
        pipe = self.r.pipeline()
        pipe.incr(k)
        pipe.expire(k, window + 1)
        n = pipe.execute()[0]
        if n > limit:
            return False, window - int(time.time() % window) + 1
        return True, 0

    def reset(self) -> None:  # pragma: no cover - tests use the memory backend
        pass


_backend = None


def get_backend():
    global _backend
    if _backend is None:
        s = get_settings()
        _backend = MemoryBackend()
        if s.app_env == "production" and s.redis_url:
            try:
                import redis
                client = redis.Redis.from_url(s.redis_url, socket_connect_timeout=1, socket_timeout=1)
                client.ping()
                _backend = RedisBackend(client)
            except Exception as exc:  # noqa: BLE001 - fall back, but loudly
                log.warning("Redis unavailable (%s); rate limits are per-process only", exc)
    return _backend


def client_ip(request: Request) -> str:
    # request.client reflects X-Forwarded-For only when uvicorn runs with --proxy-headers and the
    # proxy is in --forwarded-allow-ips (deploy/ sets this to 127.0.0.1). Never read the header here.
    return request.client.host if request.client else "unknown"


def check(key: str, limit: int, window: int) -> None:
    if not get_settings().rate_limit_enabled:
        return
    try:
        ok, retry = get_backend().hit(key, limit, window)
    except Exception as exc:  # noqa: BLE001 - never take the API down because the limiter failed
        log.error("rate limiter error: %s", exc)
        return
    if not ok:
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.",
                            headers={"Retry-After": str(retry)})


def limit(name: str, per: int, window: int):
    """FastAPI dependency: at most `per` calls per `window` seconds per client IP for this route."""
    def dep(request: Request) -> None:
        check(f"{name}:{client_ip(request)}", per, window)
    return dep
