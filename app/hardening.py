"""Small, dependency-free pieces that every route benefits from: a request id, timing,
security headers, gzip, one JSON shape for errors and a per-client write budget."""
import json
import os
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def _client_key(request):
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RequestContext(BaseHTTPMiddleware):
    """Adds X-Request-ID and X-Response-Time-ms, and refuses nothing: it only labels."""

    async def dispatch(self, request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 0 < len(incoming) <= 128 else uuid.uuid4().hex
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = f"{(time.perf_counter() - started) * 1000:.0f}"
        return response


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(self), microphone=(), payment=()")
        # Everything the app renders is its own, plus the Swagger bundle it loads from jsDelivr.
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data:; "
            "connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
        )
        if os.environ.get("VERCEL_ENV") == "production" or os.environ.get("ENV") == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


class WindowLimiter:
    """Counts writes per client inside a rolling window. Small deployments do not need Redis for this."""

    def __init__(self, limit, window_seconds):
        self.limit = limit
        self.window = window_seconds
        self.hits = {}

    def allow(self, key):
        now = time.time()
        stamps = [t for t in self.hits.get(key, []) if now - t < self.window]
        if len(stamps) >= self.limit:
            self.hits[key] = stamps
            return False
        stamps.append(now)
        self.hits[key] = stamps
        return True


def install(app, write_limiter=None, write_paths=()):
    """Wire the middleware and a single JSON error shape into a FastAPI app."""
    from fastapi import Request
    from fastapi.responses import JSONResponse as _JSON

    app.add_middleware(SecurityHeaders)
    app.add_middleware(RequestContext)

    if write_limiter is not None and write_paths:
        @app.middleware("http")
        async def _limit_writes(request: Request, call_next):
            if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path in write_paths:
                if not write_limiter.allow(_client_key(request)):
                    return _JSON(
                        {"error": "too many writes, try again later", "request_id": getattr(request.state, "request_id", None)},
                        status_code=429,
                        headers={"Retry-After": str(int(write_limiter.window))},
                    )
            return await call_next(request)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        return _JSON(
            {
                "error": "internal error",
                "request_id": getattr(request.state, "request_id", None),
                "path": request.url.path,
            },
            status_code=500,
        )
    return app


def pick_section(data, section):
    """?section= returns one part of the payload instead of the whole of it."""
    if not section:
        return data
    if section not in data:
        raise ValueError("unknown section; available: " + ", ".join(sorted(data)))
    return {section: data[section]}
