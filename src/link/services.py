import secrets
import logging

from datetime import datetime, timezone
from enum import StrEnum

from fastapi import Request

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from link import security, ratelimit
from link.settings import get_settings
from link.models.token import Token
from link.models.link import Link
from link.validators import validate_description, validate_url, validate_code

import link.actors as actors

ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
logger = logging.getLogger(__name__)


class ResolveState(StrEnum):
    OK = "ok"
    MISSING = "missing"
    GONE = "gone"


class CodeIsTaken(Exception):
    pass


class CannotUseToken(Exception):
    pass


class CodeCreationFailed(Exception):
    pass


def generate_code() -> str:
    n = get_settings().code_length
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


async def use_token(session: AsyncSession, token: Token) -> None:
    if token.revoked_at is not None:
        logger.warning("token use rejected id=%s reason=revoked", token.id)
        raise CannotUseToken("token revoked")

    token.last_used_at = datetime.now(timezone.utc)
    await session.flush()


async def create_link(
    session: AsyncSession,
    *,
    actor: actors.Kind,
    url: str,
    description: str | None = None,
    custom_code: str | None = None,
    expires_at: datetime | None = None,
) -> Link:
    url = validate_url(url)
    description = validate_description(description)

    if custom_code is not None:
        custom_code = validate_code(custom_code)
        exists = await session.scalar(select(Link.id).where(Link.code == custom_code))
        if exists is not None:
            raise CodeIsTaken(custom_code)

    if isinstance(actor, actors.Token):
        owner_token_id = actor.token.id
    elif isinstance(actor, actors.Admin):
        owner_token_id = None
    else:
        raise TypeError(f"unknown actor: {actor!r}")

    for _ in range(20):
        if custom_code is not None:
            code = custom_code
        else:
            try:
                code = validate_code(generate_code())
            except ValueError:
                continue

        link = Link(
            code=code,
            url=url,
            description=description,
            owner_token_id=owner_token_id,
            expires_at=expires_at,
        )

        try:
            async with session.begin_nested():
                session.add(link)
                await session.flush()
        except IntegrityError:
            if custom_code is not None:
                raise CodeIsTaken(custom_code) from None
            continue

        if isinstance(actor, actors.Token):
            await use_token(session, actor.token)

        return link

    logger.warning("code creation failed after 20 attempts")
    raise CodeCreationFailed("could not generate a unique code, please retry")


async def resolve_link(
    session: AsyncSession, code: str
) -> tuple[str | None, ResolveState]:
    statement = (
        update(Link)
        .where(
            Link.code == code,
            Link.deleted_at.is_(None),
            or_(Link.expires_at.is_(None), Link.expires_at > func.now()),
        )
        .values(clicks=Link.clicks + 1, last_used_at=func.now())
        .returning(Link.url)
    )

    row = (await session.execute(statement)).one_or_none()

    if row is not None:
        await session.commit()
        return row[0], ResolveState.OK

    state = (
        await session.execute(
            select(Link.deleted_at, Link.expires_at).where(Link.code == code)
        )
    ).one_or_none()

    if state is None:
        return None, ResolveState.MISSING

    return None, ResolveState.GONE


async def borrow_link(
    session: AsyncSession, code: str, actor: actors.Kind
) -> Link | None:
    statement = select(Link).where(Link.code == code, Link.deleted_at.is_(None))

    if isinstance(actor, actors.Token):
        statement = statement.where(Link.owner_token_id == actor.token.id)

    return await session.scalar(statement)


async def borrow_token(
    session: AsyncSession, token_id: int, actor: actors.Admin
) -> Token | None:
    if not isinstance(actor, actors.Admin):
        raise TypeError("admin actor required")

    statement = select(Token).where(Token.id == token_id, Token.revoked_at.is_(None))

    return await session.scalar(statement)


async def list_links(
    session: AsyncSession,
    actor: actors.Kind,
    limit: int = 20,
    offset: int = 0,
) -> list[Link]:
    where = [Link.deleted_at.is_(None)]

    if isinstance(actor, actors.Token):
        where.append(Link.owner_token_id == actor.token.id)

    items = (
        await session.scalars(
            select(Link)
            .where(*where)
            .order_by(Link.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return list(items)


async def list_tokens(
    session: AsyncSession, limit: int = 100, offset: int = 0
) -> list[Token]:
    items = (
        await session.scalars(
            select(Token)
            .where(Token.revoked_at == None)
            .order_by(Token.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return list(items)


async def create_token(session: AsyncSession, *, name: str) -> tuple[Token, str]:
    raw, digest = security.new_token()

    token = Token(name=name.strip(), hash=digest)

    session.add(token)
    await session.flush()

    return token, raw


async def revoke_token(session: AsyncSession, token_id: int) -> Token | None:
    token = await session.get(Token, token_id)

    if token is None or token.revoked_at is not None:
        return token

    token.revoked_at = datetime.now(timezone.utc)
    await session.flush()

    return token


def soft_delete(link: Link) -> Link:
    link.deleted_at = datetime.now(timezone.utc)
    return link


async def identify_actor(
    request: Request, session: AsyncSession
) -> tuple[actors.Kind | None, bool]:
    async def _touch_token(token: Token, session: AsyncSession) -> None:
        now = datetime.now(timezone.utc)

        last = token.last_used_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)

        if last is None or (now - last).total_seconds() > 60:
            token.last_used_at = now
            await session.commit()

    settings = get_settings()

    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        raw = auth[7:].strip()
        ip = request.client.host if request.client else "unknown"

        if ratelimit.is_blocked(
            ip=ip,
            max_attempts=settings.login_max_attempts,
            window_seconds=settings.login_window_seconds,
        ):
            logger.warning("bearer auth blocked ip=%s", ip)
            return None, True

        token = await session.scalar(
            select(Token).where(
                Token.hash == security.hash_token(raw),
                Token.revoked_at.is_(None),
            )
        )

        if token is None:
            ratelimit.record_failure(
                ip=ip, window_seconds=settings.login_window_seconds
            )
            logger.warning("bearer auth failed ip=%s reason=unknown-token", ip)
            return None, False

        await _touch_token(token, session)

        return actors.Token(token), False

    payload = security.read_session_cookie(
        request.cookies.get(settings.session_cookie_name)
    )
    if (
        payload
        and payload.get("kind") == "admin"
        and payload.get("u") == settings.admin_username
    ):
        return actors.Admin(), False

    return None, False
