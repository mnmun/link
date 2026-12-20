import re
from urllib.parse import urlsplit

CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED = frozenset(
    {
        "api",
        "health",
        "static",
        "login",
        "logout",
        "links",
        "tokens",
    }
)


def validate_code(value: str) -> str:
    if not CODE_RE.fullmatch(value):
        raise ValueError("code must be 3-32 chars: A-Z a-z 0-9 _ -")

    if value.lower() in RESERVED:
        raise ValueError("reserved code")

    return value


def validate_url(value: str) -> str:
    value = value.strip()

    if not value or len(value) > 2048:
        raise ValueError("invalid URL length")

    if any(ch in value for ch in "\r\n\t"):
        raise ValueError("invalid characters in URL")

    parts = urlsplit(value)

    if parts.scheme.lower() not in {"http", "https"}:
        raise ValueError("only http and https are allowed")

    if not parts.netloc or parts.username or parts.password:
        raise ValueError("invalid URL")

    if parts.fragment:
        value = value.rsplit("#", 1)[0]

    return value


def validate_description(value: str | None) -> str:
    if value is None:
        return ""

    value = value.strip()
    if len(value) > 1024:
        raise ValueError("description is too long (max 1024 chars)")

    return value
