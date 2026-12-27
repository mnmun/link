import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from link import services
from link.db import get_session
from link.settings import get_settings
from link.services import (
    identify_actor,
    CodeIsTaken,
    CannotUseToken,
    CodeCreationFailed,
)

import link.actors as actors
import link.schemas as schemas

router = APIRouter(prefix=get_settings().api_prefix, tags=["links"])
logger = logging.getLogger(__name__)


async def _require_token(
    request: Request, session: AsyncSession = Depends(get_session)
) -> actors.Token:
    actor, blocked = await identify_actor(request, session)

    if actor is None:
        if blocked is True:
            raise HTTPException(status_code=429, detail="too many attempts")

        raise HTTPException(status_code=401, detail="not authenticated")

    if not isinstance(actor, actors.Token):
        raise HTTPException(status_code=401, detail="bearer token required")

    return actor


@router.post(
    "/links/new",
    response_model=schemas.link.Return,
    status_code=status.HTTP_201_CREATED,
)
async def create_link(
    data: schemas.link.Create,
    actor: actors.Token = Depends(_require_token),
    session: AsyncSession = Depends(get_session),
):
    try:
        link = await services.create_link(
            session,
            actor=actor,
            url=data.url,
            description=data.description,
            custom_code=data.custom_code,
            expires_at=data.expires_at,
        )
    except CodeIsTaken as exc:
        raise HTTPException(409, "code already in use") from exc
    except CannotUseToken as exc:
        raise HTTPException(403, str(exc)) from exc
    except CodeCreationFailed as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    await session.commit()
    await session.refresh(link)

    logger.info("link created code=%s token=%s", link.code, actor.token.id)
    return schemas.link.Return.from_link(link)


@router.get("/links/{code}", response_model=schemas.link.Return)
async def get_link(
    code: str,
    actor: actors.Token = Depends(_require_token),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        raise HTTPException(404, "not found")

    return schemas.link.Return.from_link(link)


@router.get("/links", response_model=list[schemas.link.Return])
async def list_links(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    actor: actors.Token = Depends(_require_token),
    session: AsyncSession = Depends(get_session),
):
    links = await services.list_links(session, actor, limit, offset)
    return [schemas.link.Return.from_link(link) for link in links]


@router.patch("/links/{code}", response_model=schemas.link.Return)
async def update_link(
    code: str,
    data: schemas.link.Update,
    actor: actors.Token = Depends(_require_token),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        raise HTTPException(404, "not found")

    fields = data.model_fields_set

    try:
        link.apply_update(
            url=data.url if "url" in fields else None,
            description=data.description if "description" in fields else None,
            description_set="description" in fields,
            expires_at=data.expires_at if "expires_at" in fields else None,
            expires_set="expires_at" in fields,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    await session.commit()
    await session.refresh(link)

    logger.info("link updated code=%s token=%s", code, actor.token.id)
    return schemas.link.Return.from_link(link)


@router.delete("/links/{code}", status_code=204)
async def delete_link(
    code: str,
    actor: actors.Token = Depends(_require_token),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        raise HTTPException(404, "not found")

    services.soft_delete(link)
    await session.commit()

    logger.info("link deleted code=%s token=%s", code, actor.token.id)
    return Response(status_code=204)
