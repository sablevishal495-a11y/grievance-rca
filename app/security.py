"""HTTP hardening: security headers, request-size limit and rate limiting."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

# The interactive API docs (Swagger UI) need its CDN bundle and an inline
# bootstrap script; this relaxed policy applies to those two pages only.
DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect"})
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def client_key(request: Request) -> str:
    """Client address for rate limiting.

    On Vercel (``VERCEL=1``) the edge network overwrites
    ``x-vercel-forwarded-for`` with the real client IP, so it is trusted
    there; elsewhere the header could be spoofed and is ignored.
    """
    if os.getenv("VERCEL") == "1":
        forwarded = request.headers.get("x-vercel-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


class RateLimiter:  # pylint: disable=too-few-public-methods  # single-purpose limiter
    """Sliding-window limiter keyed by client address."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        """Record a hit for ``key``; False when it is over the limit for the window."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            if len(self._hits) > 10_000:  # bound memory under address churn
                for stale in [k for k, v in self._hits.items() if not v]:
                    del self._hits[stale]
            return True


class SecurityMiddleware(BaseHTTPMiddleware):  # pylint: disable=too-few-public-methods
    """Adds security headers, caps request bodies and rate-limits writes."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int, rate_limit_per_minute: int) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes
        self.limiter = RateLimiter(rate_limit_per_minute)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method in MUTATING_METHODS:
            length = request.headers.get("content-length")
            if length is not None and (not length.isdigit() or int(length) > self.max_body_bytes):
                return self._secure(
                    JSONResponse({"detail": "Request body too large"}, status_code=413)
                )
            if not self.limiter.allow(client_key(request)):
                limited = JSONResponse({"detail": "Too many requests"}, status_code=429)
                limited.headers["Retry-After"] = "60"
                return self._secure(limited)
        response = await call_next(request)
        if request.url.path in DOCS_PATHS:
            response.headers["Content-Security-Policy"] = DOCS_CSP
        return self._secure(response)

    @staticmethod
    def _secure(response: Response) -> Response:
        for header, value in SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        return response
