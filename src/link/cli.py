import logging

from link.settings import get_settings


def cmd_migrate() -> None:
    logging.basicConfig(level=get_settings().log_level.upper())

    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, "head")


def cmd_serve() -> None:
    try:
        settings = get_settings()
        settings.require_database_url()
        settings.require_admin_username()
        settings.require_admin_password_hash()
        settings.require_secret_key()
    except RuntimeError as exc:
        raise SystemExit(f"link serve: {exc}") from exc

    import uvicorn

    uvicorn.run(
        "link.app:create_app",
        factory=True,
        workers=settings.workers,
        host="127.0.0.1",
        port=settings.port,
        log_level=settings.log_level,
        proxy_headers=get_settings().proxy_headers,
        forwarded_allow_ips=get_settings().forwarded_allow_ips,
    )


def cmd_debug() -> None:
    import asyncio
    import os

    import uvicorn

    from link import db
    from link.app import create_app
    from link.models.base import Base
    from link import security

    is_password_hash_provided = bool(os.environ.get("ADMIN_PASSWORD_HASH", "").strip())

    os.environ.setdefault("LOG_LEVEL", "debug")
    os.environ.setdefault("HTTPS_ONLY", "false")
    os.environ.setdefault("PROXY_HEADERS", "false")
    os.environ.setdefault("SECRET_KEY", "debug-secret-key")
    os.environ.setdefault("ADMIN_USERNAME", "admin")
    if not is_password_hash_provided:
        os.environ["ADMIN_PASSWORD_HASH"] = security.hash_password("admin")

    os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()

    settings = get_settings()

    if "BASE_URL" not in os.environ:
        settings.base_url = f"http://127.0.0.1:{settings.port}"

    logging.basicConfig(level=settings.log_level.upper())

    async def _prepare_db() -> None:
        engine = db.get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_prepare_db())

    print("Admin username: " + settings.require_admin_username())

    password = "<from ADMIN_PASSWORD_HASH>" if is_password_hash_provided else "admin"
    print(f"Admin password: {password}")

    uvicorn.run(
        create_app(),
        host="127.0.0.1",
        port=settings.port,
        log_level=settings.log_level,
        proxy_headers=settings.proxy_headers,
        forwarded_allow_ips=settings.forwarded_allow_ips,
    )


def cmd_hash_password() -> None:
    import getpass

    from link import security

    password = getpass.getpass("New admin password: ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("passwords do not match")

    print(security.hash_password(password))


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(prog="link")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("serve", help="run the web server")
    sub.add_parser(
        "debug", help="run local debug server with in-memory SQLite database"
    )
    sub.add_parser("hash-password", help="print argon2 hash for admin password")

    args = parser.parse_args()

    if args.command == "migrate":
        cmd_migrate()
    elif args.command == "serve":
        cmd_serve()
    elif args.command == "debug":
        cmd_debug()
    elif args.command == "hash-password":
        cmd_hash_password()


if __name__ == "__main__":
    main()
