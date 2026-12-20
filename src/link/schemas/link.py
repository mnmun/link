from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from link.settings import get_settings
from link.models.link import Link


class Create(BaseModel):
    url: str
    description: str = Field(default="", max_length=1024)
    custom_code: str | None = None
    expires_at: datetime | None = None


class Update(BaseModel):
    url: str | None = None
    description: str | None = Field(default=None, max_length=1024)
    expires_at: datetime | None = None


class Return(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    short_url: str
    original_url: str
    description: str = ""
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    clicks: int
    last_used_at: datetime | None = None

    @classmethod
    def from_link(cls, link: Link) -> "Return":
        base = get_settings().base_url.rstrip("/")
        return cls(
            code=link.code,
            short_url=f"{base}/{link.code}",
            original_url=link.url,
            description=link.description,
            created_at=link.created_at,
            updated_at=link.updated_at,
            expires_at=link.expires_at,
            clicks=link.clicks,
            last_used_at=link.last_used_at,
        )
