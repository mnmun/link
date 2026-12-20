from datetime import datetime, timedelta, timezone

from tests.conftest import add_token, admin_cookie, token_bearer


async def test_token_can_create(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    first = await client.post(
        "/api/links/new", json={"url": "https://a.test"}, headers=token_bearer(raw)
    )
    assert first.status_code == 201


async def test_token_can_delete(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    created_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://keep.test"},
            headers=token_bearer(raw),
        )
    ).json()["code"]

    response = await client.delete(
        f"/api/links/{created_code}", headers=token_bearer(raw)
    )
    assert response.status_code == 204

    listed = await client.get("/api/links", headers=token_bearer(raw))
    assert listed.json() == []

    response = await client.get(f"/{created_code}", follow_redirects=False)
    assert response.status_code == 410


async def test_token_can_patch(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    created = await client.post(
        "/api/links/new", json={"url": "https://a.test"}, headers=token_bearer(raw)
    )
    code = created.json()["code"]

    patched = await client.patch(
        f"/api/links/{code}",
        json={"url": "https://c.test"},
        headers=token_bearer(raw),
    )
    assert patched.status_code == 200

    listed = await client.get("/api/links", headers=token_bearer(raw))
    item = next(item for item in listed.json() if item["code"] == code)
    assert item["original_url"] == "https://c.test"


async def test_clicks_count(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    response = await client.post(
        "/api/links/new",
        json={"url": "https://example.com/a#frag"},
        headers=token_bearer(raw),
    )
    assert response.status_code == 201, response.text

    data = response.json()
    assert data["original_url"] == "https://example.com/a"

    code = data["code"]
    response_1 = await client.get(f"/{code}", follow_redirects=False)
    assert response_1.status_code == 302
    assert response_1.headers["location"] == "https://example.com/a"
    assert response_1.headers["cache-control"] == "no-store"

    listed = await client.get("/api/links", headers=token_bearer(raw))
    item = next(item for item in listed.json() if item["code"] == code)
    assert item["clicks"] == 1

    response_2 = await client.get(f"/{code}", follow_redirects=False)
    assert response_2.status_code == 302

    listed = await client.get("/api/links", headers=token_bearer(raw))
    item = next(item for item in listed.json() if item["code"] == code)
    assert item["clicks"] == 2


async def test_custom_alias_conflict(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    payload = {"url": "https://example.com", "custom_code": "MyLink"}

    response = await client.post(
        "/api/links/new", json=payload, headers=token_bearer(raw)
    )
    assert response.status_code == 201

    conflict = await client.post(
        "/api/links/new", json=payload, headers=token_bearer(raw)
    )
    assert conflict.status_code == 409


async def test_token_cannot_see_other_tokens_links(env):
    client, maker, _ = env
    _, raw1 = await add_token(maker, name="t1")
    _, raw2 = await add_token(maker, name="t2")

    response = await client.post(
        "/api/links/new",
        json={"url": "https://secret.test"},
        headers=token_bearer(raw1),
    )
    code = response.json()["code"]

    assert (await client.get("/api/links", headers=token_bearer(raw2))).json() == []
    assert (
        await client.patch(
            f"/api/links/{code}",
            json={"url": "https://hijack.test"},
            headers=token_bearer(raw2),
        )
    ).status_code == 404


async def test_admin_sees_and_edits_all_links_via_web(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    created = await client.post(
        "/api/links/new", json={"url": "https://old.test"}, headers=token_bearer(raw)
    )
    code = created.json()["code"]

    admin_cookie(client, csrf="csrf")

    index = await client.get("/links")
    assert index.status_code == 200
    assert code in index.text

    edited = await client.post(
        f"/links/{code}/edit",
        data={"csrf": "csrf", "url": "https://new.test"},
        follow_redirects=False,
    )
    assert edited.status_code == 303

    resolved = await client.get(f"/{code}", follow_redirects=False)
    assert resolved.headers["location"] == "https://new.test"


async def test_admin_cookie_rejected_by_api(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    created = await client.post(
        "/api/links/new", json={"url": "https://old.test"}, headers=token_bearer(raw)
    )
    code = created.json()["code"]

    admin_cookie(client, csrf="csrf")

    assert (await client.get("/api/links")).status_code == 401
    assert (
        await client.patch(f"/api/links/{code}", json={"url": "https://hijack.test"})
    ).status_code == 401


async def test_expired_and_deleted(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

    expired_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://expired.test", "expires_at": past},
            headers=token_bearer(raw),
        )
    ).json()["code"]

    response = await client.get(f"/{expired_code}", follow_redirects=False)
    assert response.status_code == 410

    created_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://gone.test"},
            headers=token_bearer(raw),
        )
    ).json()["code"]

    response = await client.delete(
        f"/api/links/{created_code}", headers=token_bearer(raw)
    )
    assert response.status_code == 204

    response = await client.get(f"/{created_code}", follow_redirects=False)
    assert response.status_code == 410


async def test_public_redirect_without_auth(env):
    client, maker, _ = env
    _, raw = await add_token(maker)

    created_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://resolve.test/a"},
            headers=token_bearer(raw),
        )
    ).json()["code"]

    resolved = await client.get(f"/{created_code}", follow_redirects=False)
    assert resolved.headers["location"] == "https://resolve.test/a"
    assert resolved.headers["cache-control"] == "no-store"
    assert resolved.status_code == 302

    assert (await client.get(f"/api/links/{created_code}")).status_code == 405

    listed = await client.get("/api/links", headers=token_bearer(raw))
    item = next(item for item in listed.json() if item["code"] == created_code)
    assert item["clicks"] == 1


async def test_public_redirect_missing_expired_and_gone(env):
    client, maker, _ = env

    missing = await client.get("/no-such-code", follow_redirects=False)
    assert missing.status_code == 404

    _, raw = await add_token(maker)

    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

    expired_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://expired.test", "expires_at": past},
            headers=token_bearer(raw),
        )
    ).json()["code"]
    assert (
        await client.get(f"/{expired_code}", follow_redirects=False)
    ).status_code == 410

    created_code = (
        await client.post(
            "/api/links/new",
            json={"url": "https://gone.test"},
            headers=token_bearer(raw),
        )
    ).json()["code"]

    response = await client.delete(
        f"/api/links/{created_code}", headers=token_bearer(raw)
    )
    assert response.status_code == 204
    assert (
        await client.get(f"/{created_code}", follow_redirects=False)
    ).status_code == 410
