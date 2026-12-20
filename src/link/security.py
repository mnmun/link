import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError, InvalidHashError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from starlette.concurrency import run_in_threadpool

from link.settings import get_settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def verify_password_async(password_hash: str, password: str) -> bool:
    return await run_in_threadpool(verify_password, password_hash, password)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_token() -> tuple[str, str]:
    raw = "sh_" + secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def new_csrf() -> str:
    return secrets.token_urlsafe(16)


def make_admin_session_cookie(csrf: str | None = None) -> str:
    settings = get_settings()
    payload = {
        "v": 1,
        "kind": "admin",
        "u": settings.admin_username,
        "csrf": csrf or new_csrf(),
    }
    return URLSafeTimedSerializer(
        settings.require_secret_key(), salt="link-session"
    ).dumps(payload)


def read_session_cookie(value: str | None) -> dict | None:
    if not value:
        return None
    try:
        settings = get_settings()
        return URLSafeTimedSerializer(
            settings.require_secret_key(), salt="link-session"
        ).loads(value, max_age=get_settings().session_max_age)
    except (BadSignature, SignatureExpired):
        return None
