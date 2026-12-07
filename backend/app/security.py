"""Security, JWT authentication, RBAC, rate limiting, and PII/secret redaction."""

from __future__ import annotations

import base64
from collections import defaultdict, deque
from datetime import datetime, timezone
from enum import Enum
import hashlib
import hmac
import json
import re
import threading
import time
from typing import Callable, Iterable, Optional

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import (
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET_KEY,
    RATE_LIMIT_ENABLED,
    RATE_LIMIT_REQUESTS,
    RATE_LIMIT_WINDOW_SECONDS,
)


class Role(str, Enum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"
    DEPARTMENT_OFFICER = "DEPARTMENT_OFFICER"
    ANALYST = "ANALYST"
    CITIZEN = "CITIZEN"


_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    if not password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    subject: str,
    role: str,
    scopes: Optional[list[str]] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """Create an HS256-signed JWT access token."""
    if JWT_ALGORITHM != "HS256":
        raise ValueError(f"Unsupported JWT algorithm: {JWT_ALGORITHM}")

    now = int(time.time())
    ttl_minutes = expires_minutes if expires_minutes is not None else JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    exp = now + (ttl_minutes * 60)

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "role": role,
        "scopes": scopes or [],
        "iat": now,
        "exp": exp,
    }

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict:
    """Verify signature, structure, and expiration of a JWT token."""
    if not token or token.count(".") != 2:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    header_b64, payload_b64, sig_b64 = token.split(".")
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if header.get("alg") != "HS256":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unsupported token algorithm",
            headers={"WWW-Authenticate": "Bearer"},
        )

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected_sig, sig_b64):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature",
            headers={"WWW-Authenticate": "Bearer"},
        )

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(time.time()) >= int(exp):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not payload.get("sub") or not payload.get("role"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incomplete token claims",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


class AuthenticatedPrincipal:
    def __init__(self, username: str, role: str, scopes: list[str]):
        self.username = username
        self.role = role
        self.scopes = scopes


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedPrincipal:
    """FastAPI dependency enforcing Bearer JWT authentication."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = decode_access_token(credentials.credentials)
    username = str(claims["sub"])
    role = str(claims["role"]).upper()

    # Enforce live user active status and current role when user exists in DB
    db = getattr(request.state, "db", None)
    if db is not None:
        from app.models import User

        db_user = db.query(User).filter(User.username == username).first()
        if db_user is not None:
            if not db_user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="User account is deactivated",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            role = str(db_user.role).upper()

    principal = AuthenticatedPrincipal(
        username=username,
        role=role,
        scopes=list(claims.get("scopes") or []),
    )
    request.state.actor = principal.username
    request.state.actor_role = principal.role
    return principal


def require_roles(*allowed_roles: Role) -> Callable[..., AuthenticatedPrincipal]:
    """FastAPI dependency factory enforcing role-based access control."""
    allowed = {r.value for r in allowed_roles}

    def _checker(principal: AuthenticatedPrincipal = Depends(get_current_user)) -> AuthenticatedPrincipal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' is not authorized for this resource",
            )
        return principal

    return _checker


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window rate limiter (Redis-backed when configured, else process-local)."""

    def __init__(self, max_requests: int = RATE_LIMIT_REQUESTS, window_seconds: int = RATE_LIMIT_WINDOW_SECONDS):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._redis_client = None

    def _get_redis(self):
        if self._redis_client is not None:
            return self._redis_client
        import os

        redis_url = (os.getenv("RATE_LIMIT_REDIS_URL") or "").strip()
        if not redis_url:
            return None
        try:
            import redis

            self._redis_client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=1.0)
            return self._redis_client
        except Exception:
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check(self, key: str, max_requests: Optional[int] = None, window_seconds: Optional[int] = None) -> tuple[bool, int]:
        if not RATE_LIMIT_ENABLED:
            return True, 0
        limit = max_requests if max_requests is not None else self.max_requests
        window = window_seconds if window_seconds is not None else self.window_seconds

        rclient = self._get_redis()
        if rclient is not None:
            try:
                now_ms = int(time.time() * 1000)
                cutoff_ms = now_ms - (window * 1000)
                rkey = f"rl:{key}"
                pipe = rclient.pipeline()
                pipe.zremrangebyscore(rkey, 0, cutoff_ms)
                pipe.zcard(rkey)
                pipe.zadd(rkey, {f"{now_ms}:{time.monotonic_ns()}": now_ms})
                pipe.expire(rkey, window + 1)
                _, current_count, _, _ = pipe.execute()
                if int(current_count) >= limit:
                    return False, max(1, window)
                return True, 0
            except Exception:
                # Fall back to local limiter if Redis is temporarily unreachable
                pass

        now = time.monotonic()
        cutoff = now - window

        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window - now))
                return False, retry_after
            bucket.append(now)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()


_SECRET_PATTERNS: Iterable[tuple[re.Pattern[str], str]] = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(sk_[A-Za-z0-9_\-]{6,}|gsk_[A-Za-z0-9_\-]{6,}|AC[a-f0-9]{16,}|AKIA[0-9A-Z]{8,})"), "[REDACTED_KEY]"),
    (re.compile(r"(\+?\d{1,3})?(\d{6})(\d{4})"), r"\1******\3"),
)


def redact_sensitive(value: str) -> str:
    """Mask tokens, API keys, and phone numbers before logging."""
    if not value:
        return value
    masked = value
    for pattern, repl in _SECRET_PATTERNS:
        masked = pattern.sub(repl, masked)
    return masked


def record_audit_event(
    db,
    *,
    request_id: Optional[str],
    actor: Optional[str],
    role: Optional[str],
    action: str,
    resource: str,
    status_code: int,
    details: Optional[str] = None,
) -> None:
    """Persist an audit log row safely without failing the caller on audit write errors."""
    if db is None:
        return
    try:
        from app.models import AuditLog

        entry = AuditLog(
            request_id=request_id,
            actor=actor,
            role=role,
            action=action,
            resource=resource,
            status_code=status_code,
            details=redact_sensitive(details or "")[:1000] if details else None,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(entry)
        db.commit()
    except Exception:
        if db.in_transaction():
            db.rollback()
