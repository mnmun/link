from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from link import ratelimit
from link.settings import get_settings
from link.app import create_app
from link.models.token import Token
from tests.conftest import add_token, admin_cookie, token_bearer


async def test_admin_login(env):
    client, _, settings = env

    response = await client.post(
        "/login",
        data={
            "username": "admin",
            "password": "password",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    assert settings.session_cookie_name in client.cookies


async def test_admin_login_wrong_password(env):
    client, _, _ = env

    response = await client.post(
        "/login",
        data={
            "username": "admin",
            "password": "bad",
        },
    )
    assert response.status_code == 401


async def test_web_form_requires_csrf(env):
    client, _, _ = env
    admin_cookie(client, csrf="right")

    response = await client.post(
        "/links/new",
        data={
            "csrf": "wrong",
            "url": "https://example.com",
        },
    )
    assert response.status_code == 403


async def test_unauthenticated_web_redirects_to_login(env):
    client, _, _ = env

    response = await client.get("/links", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


async def test_bearer_token_auth(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    response = await client.get(
        "/api/links",
        headers=token_bearer(raw),
    )
    assert response.status_code == 200


async def test_revoked_token_rejected(env):
    client, maker, _ = env
    token_id, token_raw = await add_token(maker)

    async with maker() as session:
        token = await session.get(Token, token_id)
        token.revoked_at = datetime.now(timezone.utc)

        await session.commit()

    response = await client.get(
        "/api/links",
        headers=token_bearer(token_raw),
    )
    assert response.status_code == 401


async def test_login_rate_limited(env, monkeypatch):
    client, maker, settings = env

    monkeypatch.setattr(settings, "login_max_attempts", 2)
    monkeypatch.setattr(settings, "login_window_seconds", 900)
    ratelimit.reset()

    for _ in range(2):
        await client.post(
            "/login",
            data={
                "username": "admin",
                "password": "bad",
            },
        )

    blocked = await client.post(
        "/login",
        data={
            "username": "admin",
            "password": "bad",
        },
    )
    assert blocked.status_code == 429

    _, token = await add_token(maker)
    response = await client.get(
        "/api/links",
        headers=token_bearer(token),
    )
    assert response.status_code == 429


async def test_token_rate_limited(env, monkeypatch):
    client, maker, settings = env
    _, token = await add_token(maker)

    monkeypatch.setattr(settings, "login_max_attempts", 2)
    monkeypatch.setattr(settings, "login_window_seconds", 900)
    ratelimit.reset()

    for _ in range(2):
        response = await client.get(
            "/api/links",
            headers=token_bearer("bad-token"),
        )
        assert response.status_code == 401

    response = await client.get(
        "/api/links",
        headers=token_bearer(token),
    )
    assert response.status_code == 429
    assert response.json() == {"detail": "too many attempts"}

    response = await client.post(
        "/login",
        data={
            "username": "admin",
            "password": "password",
        },
    )
    assert response.status_code == 429


def test_server_requires_admin_username(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "")
    get_settings.cache_clear()

    try:
        with pytest.raises(RuntimeError, match="ADMIN_USERNAME"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_server_requires_admin_password_hash(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "dummy")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "")
    get_settings.cache_clear()

    try:
        with pytest.raises(RuntimeError, match="ADMIN_PASSWORD_HASH"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_server_requires_secret_key(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "dummy")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "dummy")
    monkeypatch.setenv("SECRET_KEY", "")
    get_settings.cache_clear()

    try:
        with pytest.raises(RuntimeError, match="SECRET_KEY"):
            create_app()
    finally:
        get_settings.cache_clear()
