from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Header, HTTPException

from anime_ai.core.config import settings


def _secret() -> bytes:
    value = settings.auth_secret or "development-only-secret-replace-before-deploying"
    return value.encode("utf-8")


def hash_password(password: str, salt: bytes | None = None) -> str:
    if len(password) < 10:
        raise ValueError("Password must contain at least 10 characters.")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_text, digest_text = stored.split("$", 1)
        salt = base64.urlsafe_b64decode(salt_text)
        expected = base64.urlsafe_b64decode(digest_text)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return hmac.compare_digest(actual, expected)


def create_access_token(user_id: str) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": user_id, "exp": int(time.time()) + settings.access_token_minutes * 60}).encode()
    ).decode().rstrip("=")
    signature = base64.urlsafe_b64encode(
        hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    return payload + "." + signature


def verify_access_token(token: str) -> str:
    try:
        payload, signature = token.split(".", 1)
        expected = base64.urlsafe_b64encode(
            hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()
        ).decode().rstrip("=")
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        padded = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        if int(claims["exp"]) <= int(time.time()):
            raise ValueError
        return str(claims["sub"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token.") from None


async def get_current_user_id(authorization: str | None = Header(default=None)) -> str:
    if not authorization:
        if settings.auth_required:
            raise HTTPException(status_code=401, detail="Bearer access token required.")
        return "local"
    scheme, _, token = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Use a Bearer access token.")
    return verify_access_token(token)


def sign_asset(asset_id: str, expires_at: int) -> str:
    message = f"{asset_id}:{expires_at}".encode()
    secret = (settings.asset_signing_secret or settings.auth_secret or "development-only-secret-replace-before-deploying").encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def verify_asset_signature(asset_id: str, expires_at: int, signature: str) -> bool:
    if expires_at < int(time.time()):
        return False
    return hmac.compare_digest(sign_asset(asset_id, expires_at), signature)

def assert_project_access(project_id: str, user_id: str) -> None:
    from anime_ai.services.identity import assert_project_access as check
    check(project_id, user_id)


def assert_bible_access(bible_id: str, user_id: str) -> dict:
    from anime_ai.services.identity import assert_bible_access as check
    return check(bible_id, user_id)


def assert_asset_access(asset_id: str, user_id: str) -> dict:
    from anime_ai.services.identity import assert_asset_access as check
    return check(asset_id, user_id)
