from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: Literal["debug", "info", "warning", "error", "critical"] = "info"

    database_url: str = ""

    secret_key: str = ""

    base_url: str = "http://localhost:8000"
    port: int = Field(default=8000, ge=1, le=65535)
    api_prefix: str = "/api"

    session_cookie_name: str = "link_session"
    session_max_age: int = 60 * 60 * 24 * 7
    https_only: bool = True

    code_length: int = 7

    workers: int = Field(default=2, ge=1)

    proxy_headers: bool = True
    forwarded_allow_ips: str = "127.0.0.1"

    login_max_attempts: int = 10
    login_window_seconds: int = 900

    admin_username: str = ""
    admin_password_hash: str = ""

    def require_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is required to run the server.")

        return self.database_url

    def require_secret_key(self) -> str:
        if not self.secret_key:
            raise RuntimeError("SECRET_KEY is required to run the server.")

        return self.secret_key

    def require_admin_username(self) -> str:
        value = self.admin_username.strip()

        if not value:
            raise RuntimeError("ADMIN_USERNAME is required to run the server. ")

        return value

    def require_admin_password_hash(self) -> str:
        value = self.admin_password_hash.strip()

        if not value:
            raise RuntimeError(
                "ADMIN_PASSWORD_HASH is required to run the server. "
                "Generate it with `link hash-password`."
            )

        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
