import argparse
import getpass
import logging
from pathlib import Path

from link import security
from link.settings import get_settings


def cmd_migrate() -> None:
    logging.basicConfig(level=get_settings().log_level.upper())

    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, "head")


def cmd_serve() -> None:
    try:
        settings = get_settings()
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


def cmd_hash_password() -> None:
    password = getpass.getpass("New admin password: ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("passwords do not match")
    print(security.hash_password(password))


def main() -> None:
    parser = argparse.ArgumentParser(prog="link")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("serve", help="run the web server")
    sub.add_parser("hash-password", help="print argon2 hash for admin password")

    args = parser.parse_args()

    if args.command == "migrate":
        cmd_migrate()
    elif args.command == "serve":
        cmd_serve()
    elif args.command == "hash-password":
        cmd_hash_password()


if __name__ == "__main__":
    main()
