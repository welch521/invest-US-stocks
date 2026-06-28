from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
from typing import Any

from .config import settings


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or os.urandom(16).hex()
    iterations = 260_000
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iteration_text, salt, stored = password_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        int(iteration_text),
    ).hex()
    return hmac.compare_digest(digest, stored)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _unb64url(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def create_session_token(username: str) -> str:
    expires_at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=settings.session_days)
    payload = {
        "sub": username,
        "exp": expires_at.isoformat(),
    }
    raw_payload = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signature = hmac.new(
        settings.session_secret.encode("utf-8"),
        raw_payload,
        hashlib.sha256,
    ).digest()
    return f"{_b64url(raw_payload)}.{_b64url(signature)}"


def decode_session_token(token: str) -> dict[str, Any] | None:
    try:
        encoded_payload, encoded_signature = token.split(".", 1)
        raw_payload = _unb64url(encoded_payload)
        raw_signature = _unb64url(encoded_signature)
    except Exception:
        return None
    expected = hmac.new(
        settings.session_secret.encode("utf-8"),
        raw_payload,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(raw_signature, expected):
        return None
    try:
        payload = json.loads(raw_payload.decode("utf-8"))
    except json.JSONDecodeError:
        return None
    expires_at = payload.get("exp")
    if not expires_at:
        return None
    try:
        expiry = dt.datetime.fromisoformat(expires_at)
    except ValueError:
        return None
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=dt.timezone.utc)
    if expiry < dt.datetime.now(dt.timezone.utc):
        return None
    return payload
