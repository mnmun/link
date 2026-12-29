# link

![](assets/chain.png)

A simple self-hosted URL shortener with a web interface and a REST API. Each short link can be updated after creation, and the REST API makes it easy to integrate `link` with other services.

To learn more about why `link` was created and whether it suits your needs, see [here](https://www.link.mnmun.space/M0hTtb0).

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

The `link` service stores its data in a relational database using SQLAlchemy (async), with schema migrations managed by Alembic. Normal runs (`link serve`) use PostgreSQL, while debug mode (`link debug`) uses a temporary in-memory SQLite database.

### Debug

Running the service in debug mode requires no prior setup and can be started with the `debug` argument:

```bash
link debug
```

The debug server listens on `http://127.0.0.1:8000` by default (the port can be changed with `PORT`). Debug mode always uses an in-memory SQLite database (`DATABASE_URL` is ignored) and creates tables automatically on startup, so no external database server or `link migrate` step is needed. Data is not preserved between restarts.

To sign in to the web interface, use `admin` as both the username and password (unless `ADMIN_USERNAME` or `ADMIN_PASSWORD_HASH` are set).

### Manually

To run the service in normal mode, you need a running PostgreSQL server (set up and started by you, either locally or on another host) with a database and user for `link`. You must set four required environment variables:

1. `SECRET_KEY` - secret key used to sign admin session cookies (generate with `openssl rand -hex 32`);
2. `ADMIN_USERNAME` - admin username for signing in to the web interface;
3. `ADMIN_PASSWORD_HASH` - admin password hash for signing in to the web interface (generate with `link hash-password`);
4. `DATABASE_URL` - PostgreSQL connection URL in SQLAlchemy async format using the `asyncpg` driver (for example, `postgresql+asyncpg://link:password@localhost:5432/link` over TCP or `postgresql+asyncpg://link@/link?host=/run/postgresql` for a local Unix socket).

An example of all supported environment variables with descriptions is provided in [env.example](env.example).

After setting the required environment variables, apply the database migrations and start the service with the `serve` argument:

```bash
link migrate
link serve
```

### NixOS

The NixOS module that provides `services.link` greatly simplifies configuring and running the `link` service. Keep in mind that the `link` NixOS module relies on **systemd** for process supervision, pre-start database migrations, and state directory setup. It **will not work** on non-systemd systems or standalone Nix installations outside NixOS.

1. Create `/etc/link/env`:

```bash
sudo mkdir -p /etc/link && sudo install -m 600 /dev/null /etc/link/env
```

with secrets:

```dotenv
SECRET_KEY='some_secret_key'
ADMIN_PASSWORD_HASH='$argon2id$v=19$m=65536,t=3,p=4$...'
```

By default (`services.link.postgres.enable = true`), PostgreSQL is set up automatically: the module enables the PostgreSQL service, creates the database and user (`link` by default, configurable via `services.link.postgres.databaseName` and `services.link.postgres.databaseUser`), sets `DATABASE_URL` to connect over the local Unix socket, and applies database migrations before starting the service. No database credentials are needed in `/etc/link/env`.

If you prefer to use an external PostgreSQL server, set `services.link.postgres.enable = false` and provide `DATABASE_URL` in `/etc/link/env` yourself. Migrations will still be applied automatically before the service starts.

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

> [!NOTE]
> With the default `httpsOnly = true` setting, Bearer-token API requests are accepted only over HTTPS. The admin session cookie is also marked `Secure`, so browsers will not send it over plain HTTP. For local testing without TLS, set `httpsOnly = false`.

```nix
services = {
  link = {
    # Enable the link service
    enable = true;

    # Public domain without https://
    domain = "www.example.com";

    # Admin username for the web interface (default: "admin")
    # adminUsername = "admin";

    # Env-file with SECRET_KEY and ADMIN_PASSWORD_HASH (and DATABASE_URL if postgres.enable = false) (default: "/etc/link/env")
    # environmentFile = "/etc/link/env";

    # Local port the HTTP server listens on (default: 8000)
    # port = 8000;

    # URL prefix for API routes (default: "/api")
    # apiPrefix = "/api";

    # Only accept Bearer tokens over HTTPS and mark session cookies as Secure (default: true)
    # httpsOnly = true;

    # Trust X-Forwarded-* headers from the reverse proxy (default: true)
    # proxyHeaders = true;

    # Trusted proxy IPs/CIDRs for X-Forwarded-* headers, comma-separated (default: "127.0.0.1")
    # forwardedAllowIps = "127.0.0.1";

    # Maximum failed admin/token auth attempts before temporary blocking (default: 10)
    # loginMaxAttempts = 10;

    # Time window in seconds for counting failed auth attempts (default: 900)
    # loginWindowSeconds = 900;

    # System user that runs the service (default: "link")
    # serviceUser = "link";

    # Enable the built-in Caddy reverse proxy and open ports 80 and 443 (default: true)
    # enableCaddy = true;

    postgres = {
      # Enable the built-in PostgreSQL service (default: true)
      # enable = true;

      # PostgreSQL database name (default: "link")
      # databaseName = "link";

      # PostgreSQL database user (default: "link")
      # databaseUser = "link";
    };
  };
};
```

## License

[MIT](LICENSE)
