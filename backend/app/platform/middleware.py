"""Request context, access logging and security headers.

Every response carries X-Request-ID (client-supplied if safe, else generated) and X-Response-Time-ms, plus baseline
security headers. Access logs record method, path (never the query string), status, duration, request id and user id.
"""
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.observability import request_id_var, user_id_var

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
access_log = logging.getLogger("fireline.access")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# API responses are data, never documents: forbid everything. Swagger UI (/docs) needs its CDN assets, so it is exempt.
API_CSP = "default-src 'none'; frame-ancestors 'none'"
REPORT_CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        from app.core.config import settings

        rid = request.headers.get("x-request-id", "")
        rid = rid if _SAFE_ID.match(rid) else uuid.uuid4().hex
        request.state.request_id = rid
        tok_r, tok_u = request_id_var.set(rid), user_id_var.set(None)
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            ms = (time.perf_counter() - t0) * 1000
            uid = getattr(request.state, "user_id", None)
            if not request.url.path.startswith(("/assets", "/favicon")):
                access_log.info("%s %s %s %.1fms", request.method, request.url.path, status, ms,
                                extra={"method": request.method, "path": request.url.path, "status": status,
                                       "duration_ms": round(ms, 1), "user": uid})
            request_id_var.reset(tok_r)
            user_id_var.reset(tok_u)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Response-Time-ms"] = f"{ms:.1f}"
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        path = request.url.path
        if not (path.startswith("/docs") or path.startswith("/redoc")):
            ctype = response.headers.get("content-type", "")
            response.headers.setdefault("Content-Security-Policy", REPORT_CSP if ctype.startswith("text/html") else API_CSP)
        if settings.hsts_enabled:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if path.startswith(f"{settings.api_prefix}/auth") or path.startswith(f"{settings.api_prefix}/users"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)
