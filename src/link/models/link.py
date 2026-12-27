from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from link.validators import validate_description, validate_url
from .base import Base


class Link(Base):
    __tablename__ = "links"
    __table_args__ = (
        Index("ix_links_code", "code", unique=True),
        Index("ix_links_owner_token", "owner_token_id"),
        Index("ix_links_active_code", "code", "deleted_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    owner_token_id: Mapped[int | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="SET NULL"), nullable=True
    )
    owner_token = relationship("Token", lazy="selectin")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    clicks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def apply_update(
        self,
        *,
        url: str | None = None,
        description: str | None = None,
        description_set: bool = False,
        expires_at: datetime | None = None,
        expires_set: bool = False,
        owner_token_id: int | None = None,
        owner_token_id_set: bool = False,
    ) -> None:
        if url is not None:
            self.url = validate_url(url)

        if description_set:
            self.description = validate_description(description)

        if expires_set:
            self.expires_at = expires_at

        if owner_token_id_set:
            self.owner_token_id = owner_token_id
