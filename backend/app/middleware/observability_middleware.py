"""Structured observability, request ID correlation, PII redaction, and rate limiting."""

from __future__ import annotations

import json
import logging
import time
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.security import rate_limiter, redact_sensitive

logger = logging.getLogger("digital_democracy.access")

_EXEMPT_RATE_LIMIT_PATHS = {"/", "/health"}


class ObservabilityAndRateLimitMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, enforce sliding-window rate limits, and emit structured logs."""

    async def dispatch(self, request: Request, call_next):
        request_id = (request.headers.get("X-Request-ID") or "").strip() or str(uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()

        client_ip = request.client.host if request.client else "unknown"
        path = request.url.path

        if path not in _EXEMPT_RATE_LIMIT_PATHS and not path.startswith("/public/"):
            allowed, retry_after = rate_limiter.check(f"{client_ip}:{path}")
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
                    content={"detail": "Rate limit exceeded. Please retry later.", "retry_after": retry_after},
                )

        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id

        actor = getattr(request.state, "actor", None)
        log_record = {
            "request_id": request_id,
            "method": request.method,
            "path": redact_sensitive(path),
            "status_code": response.status_code,
            "latency_ms": latency_ms,
            "actor": actor,
            "client_ip": client_ip,
        }
        logger.info(json.dumps(log_record))
        return response
