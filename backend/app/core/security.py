from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from fastapi import Request

from app.core.config import Settings, get_settings

SESSION_COOKIE_NAME = "intellideploy_session"
CSRF_COOKIE_NAME = "intellideploy_csrf"
CSRF_HEADER_NAME = "x-csrf-token"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return base64.b64encode(salt + digest).decode("ascii")


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        raw = base64.b64decode(stored_hash)
        if len(raw) <= 16:
            return False
        salt, expected = raw[:16], raw[16:]
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
        return hmac.compare_digest(expected, actual)
    except Exception:
        return False


def create_session_token(user_id: str, session_id: str | None = None, settings: Settings | None = None) -> tuple[str, str, datetime]:
    cfg = settings or get_settings()
    jti = session_id or str(uuid4())
    now = int(time.time())
    exp = now + cfg.session_ttl_seconds
    payload = {"sub": user_id, "jti": jti, "iat": now, "exp": exp}
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(cfg.session_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}", jti, datetime.fromtimestamp(exp, tz=timezone.utc)


def decode_session_token(token: str, settings: Settings | None = None) -> dict | None:
    cfg = settings or get_settings()
    if not token or "." not in token:
        return None
    try:
        body, signature = token.rsplit(".", 1)
        expected = hmac.new(cfg.session_secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        padded = body + "=" * (-len(body) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(claims, dict):
            return None
        if int(claims.get("exp", 0)) < int(time.time()):
            return None
        if not claims.get("sub") or not claims.get("jti"):
            return None
        return claims
    except Exception:
        return None


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf_request(request: Request, settings: Settings | None = None) -> tuple[bool, str]:
    cfg = settings or get_settings()
    if not cfg.csrf_protection_enabled:
        return True, ""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return True, ""

    # Verify Origin or Referer when sent by a browser against configured CORS origins.
    allowed = set(cfg.cors_origin_list)
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in allowed:
        return False, "Invalid request origin"

    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if csrf_cookie:
        if not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            return False, "Invalid or missing CSRF token"
    elif origin and origin.rstrip("/") not in allowed:
        return False, "Cross-origin request rejected"

    return True, ""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter for auth and abuse protection."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str, max_attempts: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)


auth_rate_limiter = SlidingWindowRateLimiter()
