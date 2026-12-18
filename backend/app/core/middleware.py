"""Pure-ASGI middleware (safe for WebSockets and streaming): request id + access log, security
headers, request body size cap, and a coarse global per-IP rate limit."""
import json
import logging
import time
import uuid

from starlette.responses import JSONResponse

from app.core import ratelimit
from app.core.config import get_settings

access_log = logging.getLogger("access")

# Never rate-limited globally: health checks and payment webhooks (Razorpay retries from its own IPs).
_EXEMPT_PREFIXES = ("/api/v1/health", "/api/v1/payments/webhook")


def _hdr(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


class HardeningMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        s = get_settings()
        path = scope["path"]
        rid = (_hdr(scope, b"x-request-id") or "")[:64] or uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        start = time.perf_counter()
        status_holder = {"code": 500}

        async def send_wrapped(message):
            if message["type"] == "http.response.start":
                status_holder["code"] = message["status"]
                headers = list(message.get("headers", []))
                headers += [
                    (b"x-request-id", rid.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
                    (b"cache-control", b"no-store"),
                ]
                if not s.docs_enabled or s.app_env == "production":
                    headers.append((b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"))
                if s.app_env == "production":
                    headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                message = {**message, "headers": headers}
            await send(message)

        async def reject(status: int, detail: str, extra: dict | None = None):
            resp = JSONResponse({"detail": detail}, status_code=status, headers=extra or {})
            await resp(scope, receive, send_wrapped)

        try:
            # 1. body size cap (Content-Length based; chunked bodies without a length are capped by the
            #    reverse proxy: nginx client_max_body_size).
            cl = _hdr(scope, b"content-length")
            cap = s.max_upload_bytes if path.startswith("/api/v1/admin/knowledge") else s.max_body_bytes
            if cl and cl.isdigit() and int(cl) > cap:
                await reject(413, "Request body too large")
                return
            # 2. coarse global limit per IP
            if s.rate_limit_enabled and not path.startswith(_EXEMPT_PREFIXES):
                client = scope.get("client")
                ip = client[0] if client else "unknown"
                try:
                    ok, retry = ratelimit.get_backend().hit(f"global:{ip}", s.rate_limit_global_per_minute, 60)
                except Exception:  # noqa: BLE001
                    ok, retry = True, 0
                if not ok:
                    await reject(429, "Too many requests. Please slow down.", {"retry-after": str(retry)})
                    return
            await self.app(scope, receive, send_wrapped)
        finally:
            ms = int((time.perf_counter() - start) * 1000)
            rec = {"request_id": rid, "method": scope["method"], "path": path,
                   "status": status_holder["code"], "ms": ms}
            access_log.info(json.dumps(rec) if s.log_json else
                            f"{rec['method']} {path} {rec['status']} {ms}ms rid={rid}")


def configure_logging() -> None:
    s = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(message)s" if s.log_json else
                        "%(asctime)s %(levelname)s %(name)s: %(message)s", force=False)
