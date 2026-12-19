"""Local password for the pattern lab. The token never leaves this machine."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path


def load_token(path: Path, env_name: str = "ML_LAB_TOKEN") -> str:
    from_env = os.environ.get(env_name, "").strip()
    if from_env:
        return from_env
    if path.exists():
        saved = path.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(18)
    path.write_text(token, encoding="utf-8")
    return token


def sign_session(token: str) -> str:
    return hmac.new(token.encode("utf-8"), b"lab-ok", hashlib.sha256).hexdigest()


def session_ok(cookie: str | None, token: str) -> bool:
    if not cookie:
        return False
    return hmac.compare_digest(cookie, sign_session(token))


def password_ok(password: str, token: str) -> bool:
    given = password.encode("utf-8")
    expected = token.encode("utf-8")
    if len(given) != len(expected):
        return False
    return hmac.compare_digest(given, expected)
