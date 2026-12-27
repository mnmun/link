from datetime import datetime, timedelta, timezone

from tests.conftest import add_token, admin_cookie, token_bearer


async def test_token_create_link(env):
    client, maker, _ = env
    _, token = await add_token(maker)

    response = await client.post(
        "/api/links/new",
        json={"url": "https://a.test"},
        headers=token_bearer(token),
    )
    assert response.status_code == 201

    code = response.json()["code"]

    response = await client.get(f"/{code}")
    assert response.status_code == 302
    assert response.headers["location"] == "https://a.test"

    return code, token


async def test_token_delete_link(env):
    client, maker, _ = env

    code, token = await test_token_create_link(env)

    response = await client.delete(
        f"/api/links/{code}",
        headers=token_bearer(token),
    )
    assert response.status_code == 204

    response = await client.get(f"/{code}")
    assert response.status_code == 410


async def test_token_patch_link(env):
    client, maker, _ = env

    code, token = await test_token_create_link(env)

    response = await client.patch(
        f"/api/links/{code}",
        json={"url": "https://b.test", "description": "new description"},
        headers=token_bearer(token),
    )
    assert response.status_code == 200

    response = await client.get(
        f"/api/links/{code}",
        headers=token_bearer(token),
    )
    assert response.status_code == 200
    assert response.json()["original_url"] == "https://b.test"
    assert response.json()["description"] == "new description"


async def test_clicks_count(env):
    client, maker, _ = env

    _, token = await add_token(maker)

    response = await client.post(
        "/api/links/new",
        json={"url": "https://example.com"},
        headers=token_bearer(token),
    )
    assert response.status_code == 201
    assert response.json()["original_url"] == "https://example.com"

    code = response.json()["code"]

    response = await client.get(f"/{code}", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.com"
    assert response.headers["cache-control"] == "no-store"

    response = await client.get(
        f"api/links/{code}",
        headers=token_bearer(token),
    )
    assert response.status_code == 200
    assert response.json()["clicks"] == 1

    response = await client.get(f"/{code}", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.com"
    assert response.headers["cache-control"] == "no-store"

    response = await client.get(
        f"api/links/{code}",
        headers=token_bearer(token),
    )
    assert response.status_code == 200
    assert response.json()["clicks"] == 2


async def test_custom_code_conflict(env):
    client, maker, _ = env

    _, token = await add_token(maker)

    payload = {"url": "https://example.com", "custom_code": "MyLink"}

    response = await client.post(
        "/api/links/new",
        json=payload,
        headers=token_bearer(token),
    )
    assert response.status_code == 201

    response = await client.post(
        "/api/links/new",
        json=payload,
        headers=token_bearer(token),
    )
    assert response.status_code == 409


async def test_links_are_private(env):
    client, maker, _ = env

    _, token_1 = await add_token(maker, name="token_1")

    response = await client.post(
        "/api/links/new",
        json={"url": "https://secret.test"},
        headers=token_bearer(token_1),
    )
    code = response.json()["code"]

    _, token_2 = await add_token(maker, name="token_2")

    response = await client.get(
        f"/api/links/{code}",
        headers=token_bearer(token_2),
    )
    assert response.status_code == 404

    response = await client.patch(
        f"/api/links/{code}",
        json={"url": "https://hijack.test"},
        headers=token_bearer(token_2),
    )
    assert response.status_code == 404


async def test_admin_edits_links(env):
    client, maker, _ = env

    _, token_1 = await add_token(maker)

    response = await client.post(
        "/api/links/new",
        json={"url": "https://old.test"},
        headers=token_bearer(token_1),
    )
    code = response.json()["code"]

    admin_cookie(client, csrf="csrf")

    response = await client.get("/links")
    assert response.status_code == 200
    assert code in response.text

    token_2_id, token_2 = await add_token(maker)

    response = await client.post(
        f"/links/{code}/edit",
        data={
            "csrf": "csrf",
            "url": "https://new.test",
            "description": "new description",
            "owner_token": token_2_id,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    response = await client.get(f"/api/links/{code}", headers=token_bearer(token_2))
    assert response.json()["original_url"] == "https://new.test"
    assert response.json()["description"] == "new description"


# TODO
# async def test_admin_edits_tokens(env):
#     client, maker, _ = env

#     token_id, token = await add_token(maker)

#     admin_cookie(client, csrf="csrf")

#     response = await client.post(
#         f"/tokens/{token_id}/edit",
#         data={
#             "csrf": "csrf",
#             "name": "test name",
#         },
#         follow_redirects=False,
#     )
#     assert response.status_code == 1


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

    assert (await client.get(f"/api/links/{created_code}")).status_code == 401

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
