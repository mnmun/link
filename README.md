# link

![](assets/chain.png)

A simple self-hosted URL shortener with a web interface and a REST API. Each short link can be updated after creation, and the REST API makes it easy to integrate `link` with other services.

For example, https://www.link.mnmun.space/jVDf79L redirects to this repository.

Deployed using [`catch`](https://github.com/mnmun/catch).

## Web interface

The web interface is used to create API tokens and to manage all existing links. Signing in to the admin panel requires the `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH` environment variables. To generate a password hash, run `link hash-password`. For configuration details see [here](#running).

## REST API

To integrate `link` with other services, use secret tokens created in the web interface. A token looks like this:

`sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA`

A token can create new links, list them, update them, and delete links that were created with that same token.

The default API base path is `/api`.

All request and response bodies are JSON. Time values (such as `expires_at`) use ISO 8601 format.

### Authentication

All API requests require a Bearer token:

```http
Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
```

### Create a link

`POST /api/links/new`

Request body fields:

- `url` (string, required) - destination URL;
- `description` (string, optional) - link description;
- `custom_code` (string, optional) - custom short code;
- `expires_at` (string, optional) - expiration time in ISO 8601 format.

Request:

```bash
curl -sS -X POST "https://www.example.com/api/links/new" \
  -H "Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://github.com/mnmun/link",
    "description": "optional description",
    "custom_code": "optional_custom_code",
    "expires_at": "2030-01-01T23:59:59Z"
  }'
```

Response (`201 Created`):

```json
{
  "code": "optional_custom_code",
  "short_url": "https://www.example.com/optional_custom_code",
  "original_url": "https://github.com/mnmun/link",
  "description": "optional description",
  "created_at": "2026-12-21T07:28:42.026226Z",
  "updated_at": "2026-12-21T07:28:42.026226Z",
  "expires_at": "2030-01-01T23:59:59Z",
  "clicks": 0,
  "last_used_at": null
}
```

### Update a link

`PATCH /api/links/{code}`

Only include the fields you want to change (`url`, `description`, `expires_at`).

Request:

```bash
curl -sS -X PATCH "https://www.example.com/api/links/optional_custom_code" \
  -H "Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://new.link.com",
    "description": "new description"
  }'
```

Response (`200 OK`):

```json
{
  "code": "optional_custom_code",
  "short_url": "https://www.example.com/optional_custom_code",
  "original_url": "https://new.link.com",
  "description": "new description",
  "created_at": "2026-12-21T07:28:42.026226Z",
  "updated_at": "2026-12-21T07:36:53.126470Z",
  "expires_at": "2030-01-01T23:59:59Z",
  "clicks": 0,
  "last_used_at": null
}
```

### Get your link

`GET /api/links/{code}`

Request:

```bash
curl -sS "https://www.example.com/api/links/optional_custom_code" \
  -H "Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
```

Response (`200 OK`):

```json
{
  "code": "optional_custom_code",
  "short_url": "https://www.example.com/optional_custom_code",
  "original_url": "https://new.link.com",
  "description": "new description",
  "created_at": "2026-12-21T07:28:42.026226Z",
  "updated_at": "2026-12-21T07:36:53.126470Z",
  "expires_at": "2030-01-01T23:59:59Z",
  "clicks": 0,
  "last_used_at": null
}
```

### List your links

`GET /api/links?limit=20&offset=0`

Query parameters:

- `limit` (integer, optional, default `20`, max `100`);
- `offset` (integer, optional, default `0`).

Request:

```bash
curl -sS "https://www.example.com/api/links?limit=20&offset=0" \
  -H "Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
```

Response (`200 OK`):

```json
[
  {
    "code": "optional_custom_code",
    "short_url": "https://www.example.com/optional_custom_code",
    "original_url": "https://new.link.com",
    "description": "new description",
    "created_at": "2026-12-21T07:28:42.026226Z",
    "updated_at": "2026-12-21T07:36:53.126470Z",
    "expires_at": "2030-01-01T23:59:59Z",
    "clicks": 0,
    "last_used_at": null
  }
]
```

### Delete a link

`DELETE /api/links/{code}`

Request:

```bash
curl -sS -i -X DELETE "https://www.example.com/api/links/optional_custom_code" \
  -H "Authorization: Bearer sh_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
```

Response (`204 No Content`): no response body.

### Errors

Common error responses:

- `401 Unauthorized` - missing or invalid token;
- `403 Forbidden` - Bearer token used over HTTP when `httpsOnly` is enabled (or a revoked token during link creation);
- `404 Not Found` - link not found (or not owned by this token);
- `409 Conflict` - the requested custom code is already in use;
- `422 Unprocessable Entity` - invalid input data;
- `429 Too Many Requests` - too many authentication attempts;
- `503 Service Unavailable` - failed to generate a unique short code.

## Running

### Debug

Running the service in debug mode requires no prior setup and can be started with the `debug` argument:

```bash
link debug
```

The debug server listens on `http://127.0.0.1:8000` by default (the port can be changed with `PORT`). In debug mode, an in-memory SQLite database is used, so data is not preserved between restarts.

To sign in to web interface use `admin` as both the username and password (unless `ADMIN_USERNAME` or `ADMIN_PASSWORD_HASH` are set).

### Manually

To run the service in normal mode, you must set four required environment variables:

1. `SECRET_KEY` - secret key used to sign admin session cookies (generate with `openssl rand -hex 32`);
2. `ADMIN_USERNAME` - admin username for signing in to the web interface;
3. `ADMIN_PASSWORD_HASH` - admin password hash for signing in to the web interface (generate with `link hash-password`);
4. `DATABASE_URL` - database connection URL.

An example of all supported environment variables with descriptions is provided in [env.example](env.example).

After setting the required environment variables, apply the database migrations and start the service with the `serve` argument:

```bash
link migrate
link serve
```

### NixOS

The NixOS module that provides `services.link` greatly simplifies configuring and running the `link` service.

1. Create `/etc/link/env`:

```bash
sudo mkdir -p /etc/link && sudo install -m 600 /dev/null /etc/link/env
```

with secrets:

```dotenv
SECRET_KEY='some_secret_key'
ADMIN_PASSWORD_HASH='$argon2id$v=19$m=65536,t=3,p=4$...'
```

By default, the NixOS service enables the built-in PostgreSQL database and sets `DATABASE_URL` automatically. If you do not plan to use the built-in database, set `services.link.postgres.enable = false` and provide `DATABASE_URL` in `/etc/link/env` by yourself.

Setting up the `ADMIN_USERNAME` is done using the `services.link.adminUsername` option, which default to `admin`.

For information on generating the values, see [here](#manually).

2. Add `link` to your `flake.nix` `inputs`:

```nix
inputs = {
  link.url = "github:mnmun/link/main";
}
```

3. Import the NixOS module:

```nix
nixosConfigurations = {
  host = nixpkgs.lib.nixosSystem {
    modules = [
      inputs.link.nixosModules.default
    ];
  };
};
```

4. Enable and configure the service:

```nix
services = {
  link = {
    enable = true;
    domain = "www.example.com";
  };
};
```

> [!NOTE]
> With the default `httpsOnly = true` setting, Bearer-token API requests are accepted only over HTTPS. The admin session cookie is also marked `Secure`, so browsers will not send it over plain HTTP. For local testing without TLS, set `httpsOnly = false`.

The configuration above is the minimum required. See [flake.nix](flake.nix) for all available options.

## License

[MIT](LICENSE)
