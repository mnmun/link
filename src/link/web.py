import hmac
import logging

from http import HTTPStatus
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from link import ratelimit, security, services
from link.models import Token
from link.settings import get_settings
from link.actors import Admin
from link.db import get_session
from link.services import (
    identify_actor,
    CodeIsTaken,
    CannotUseToken,
    CodeCreationFailed,
)

router = APIRouter(tags=["web"])
logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _get_csrf(request: Request) -> str:
    payload = security.read_session_cookie(
        request.cookies.get(get_settings().session_cookie_name)
    )
    return (payload or {}).get("csrf", "")


def _check_csrf(submitted: str | None, expected: str) -> None:
    if not submitted or not expected or not hmac.compare_digest(submitted, expected):
        raise HTTPException(status_code=403, detail="invalid csrf")


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _csrf_context(request: Request, **extra):
    return {"request": request, "csrf": _get_csrf(request), **extra}


def _context(request: Request, **extra):
    return {"request": request, **extra}


class AdminRequired(Exception):
    pass


async def _require_admin(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Admin:
    actor, _ = await identify_actor(request, session)

    if not isinstance(actor, Admin):
        raise AdminRequired()

    return actor


@router.get("/")
async def index_page(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    actor, _ = await identify_actor(request, session)

    if isinstance(actor, Admin):
        return RedirectResponse("/links", status_code=303)

    return templates.TemplateResponse(
        request,
        "index.html",
        _context(
            request,
            error=None,
        ),
    )


@router.get("/login")
async def redirect_to_index(request: Request):
    return RedirectResponse("/", status_code=303)


@router.post("/login")
async def login(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    actor, _ = await identify_actor(request, session)

    if isinstance(actor, Admin):
        return RedirectResponse("/links", status_code=303)

    settings = get_settings()

    form = await request.form()
    username = str(form.get("username", ""))
    password = str(form.get("password", ""))
    ip = request.client.host if request.client else "unknown"

    if ratelimit.is_blocked(
        ip=ip,
        max_attempts=settings.login_max_attempts,
        window_seconds=settings.login_window_seconds,
    ):
        logger.warning("admin login blocked ip=%s", ip)
        return templates.TemplateResponse(
            request,
            "index.html",
            _context(
                request,
                error="Too many attempts",
            ),
            status_code=429,
        )

    ok = username == settings.admin_username and await security.verify_password_async(
        settings.admin_password_hash.strip(), password
    )
    if not ok:
        ratelimit.record_failure(ip=ip, window_seconds=settings.login_window_seconds)
        logger.warning("admin login failed ip=%s username=%r", ip, username[:64])
        return templates.TemplateResponse(
            request,
            "index.html",
            _context(
                request,
                error="Invalid credentials",
            ),
            status_code=401,
        )

    logger.info("admin login ok ip=%s", ip)

    response = RedirectResponse("/links", status_code=303)
    response.set_cookie(
        settings.session_cookie_name,
        security.make_admin_session_cookie(),
        httponly=True,
        samesite="lax",
        secure=settings.https_only,
        max_age=settings.session_max_age,
    )

    return response


@router.post("/logout")
async def logout(
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(get_settings().session_cookie_name)

    return response


@router.get("/links")
async def index(
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    links = await services.list_links(session, actor, limit=50, offset=0)

    return templates.TemplateResponse(
        request,
        "links.html",
        _csrf_context(
            request,
            active_page="links",
            links=links,
        ),
    )


@router.get("/links/new")
async def create_link_page(
    request: Request,
    actor: Admin = Depends(_require_admin),
):
    return templates.TemplateResponse(
        request,
        "link_new.html",
        _csrf_context(
            request,
            active_page="links",
        ),
    )


@router.post("/links/new")
async def create_link(
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    url = str(form.get("url", ""))
    description = str(form.get("description", ""))
    custom_code = str(form.get("custom_code", "")) or None
    expires_raw = str(form.get("expires_at", "")) or None

    try:
        link = await services.create_link(
            session,
            actor=actor,
            url=url,
            description=description,
            custom_code=custom_code,
            expires_at=_parse_datetime(expires_raw),
        )
    except (CodeIsTaken, CannotUseToken, CodeCreationFailed, ValueError) as exc:
        status_code = 503 if isinstance(exc, CodeCreationFailed) else 400

        return templates.TemplateResponse(
            request,
            "link_new.html",
            _csrf_context(
                request,
                active_page="links",
                custom_code=custom_code,
                url=url,
                description=description,
                expires_value=str(form.get("expires_at", "")),
                error=str(exc),
            ),
            status_code=status_code,
        )

    await session.commit()
    await session.refresh(link)

    logger.info("link created code=%s actor=admin", link.code)
    return RedirectResponse(f"/links", status_code=303)


@router.get("/links/{code}/edit")
async def edit_link(
    code: str,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    expires_value = (
        link.expires_at.strftime("%Y-%m-%dT%H:%M") if link.expires_at else ""
    )

    tokens = await services.list_tokens(session)

    return templates.TemplateResponse(
        request,
        "link_edit.html",
        _csrf_context(
            request,
            active_page="links",
            code=code,
            link=link,
            description_value=link.description,
            expires_value=expires_value,
            tokens=tokens,
            error=None,
        ),
    )


@router.post("/links/{code}/edit")
async def save_link(
    code: str,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    tokens = await services.list_tokens(session)

    url = str(form.get("url", ""))
    description = str(form.get("description", ""))
    expires_raw = str(form.get("expires_at", "")) or None
    owner_token_id_raw = str(form.get("owner_token", "")) or None

    try:
        expires_at = _parse_datetime(expires_raw)

        if owner_token_id_raw:
            try:
                owner_token_id = int(owner_token_id_raw)
            except ValueError:
                raise ValueError(
                    f"invalid owner token id: {owner_token_id_raw!r}"
                ) from None

            if await session.get(Token, owner_token_id) is None:
                raise ValueError(f"unknown token id: {owner_token_id}")
        else:
            owner_token_id = None

        link.apply_update(
            url=url,
            description=description,
            description_set=True,
            expires_at=expires_at,
            expires_set=True,
            owner_token_id=owner_token_id,
            owner_token_id_set=True,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "link_edit.html",
            _csrf_context(
                request,
                active_page="links",
                code=code,
                link=link,
                description_value=description,
                expires_value=str(form.get("expires_at", "")),
                tokens=tokens,
                error=str(exc),
            ),
            status_code=400,
        )

    await session.commit()
    await session.refresh(link)

    logger.info("link updated code=%s actor=admin", code)
    return RedirectResponse("/links", status_code=303)


@router.post("/links/{code}/delete")
async def delete_link(
    code: str,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    link = await services.borrow_link(session, code, actor)

    if link is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    services.soft_delete(link)
    await session.commit()

    logger.info("link deleted code=%s actor=admin", code)
    return RedirectResponse("/links", status_code=303)


@router.get("/tokens")
async def tokens_page(
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    tokens = await services.list_tokens(session)

    return templates.TemplateResponse(
        request,
        "tokens.html",
        _csrf_context(
            request,
            active_page="tokens",
            tokens=tokens,
        ),
    )


@router.get("/tokens/new")
async def create_token_page(
    request: Request,
    actor: Admin = Depends(_require_admin),
):
    return templates.TemplateResponse(
        request,
        "token_new.html",
        _csrf_context(
            request,
            active_page="tokens",
        ),
    )


@router.post("/tokens/new")
async def create_token(
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    # TODO add validate_name()
    name = str(form.get("name", "")).strip()

    if not name or len(name) > 64:
        return templates.TemplateResponse(
            request,
            "token_new.html",
            _csrf_context(
                request,
                active_page="tokens",
                name=name,
                error="name must be 1-64 chars",
            ),
            status_code=400,
        )

    try:
        token, raw = await services.create_token(session, name=name)
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "token_new.html",
            _csrf_context(
                request,
                error=str(exc),
            ),
            status_code=400,
        )

    await session.commit()
    await session.refresh(token)

    logger.info("token created id=%s name=%r", token.id, token.name)
    return templates.TemplateResponse(
        request,
        "token_created.html",
        _csrf_context(
            request,
            active_page="tokens",
            token=token,
            raw_token=raw,
        ),
    )


@router.get("/tokens/{token_id}/edit")
async def edit_token(
    token_id: int,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    token = await services.borrow_token(session, token_id, actor)

    if token is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    return templates.TemplateResponse(
        request,
        "token_edit.html",
        _csrf_context(
            request,
            active_page="tokens",
            id=token.id,
            name=token.name,
        ),
    )


@router.post("/tokens/{token_id}/edit")
async def save_token(
    token_id: int,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    token = await services.borrow_token(session, token_id, actor)

    if token is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    # TODO add validate_name()
    name = str(form.get("name", "")).strip()

    if not name or len(name) > 64:
        return templates.TemplateResponse(
            request,
            "token_edit.html",
            _csrf_context(
                request,
                active_page="tokens",
                id=token.id,
                name=name,
                error="name must be 1-64 chars",
            ),
            status_code=400,
        )

    try:
        token.apply_update(
            name=name,
        )
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "token_edit.html",
            _csrf_context(
                request,
                active_page="tokens",
                id=token.id,
                name=name,
                error=str(exc),
            ),
            status_code=400,
        )

    await session.commit()
    await session.refresh(token)

    logger.info("token updated name=%s actor=admin", name)
    return RedirectResponse("/tokens", status_code=303)


@router.post("/tokens/{token_id}/revoke")
async def revoke_token(
    token_id: int,
    request: Request,
    actor: Admin = Depends(_require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await request.form()
    _check_csrf(str(form.get("csrf", "")), _get_csrf(request))

    token = await services.revoke_token(session, token_id)

    if token is None:
        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            _context(
                request,
                code=code,
                status=HTTPStatus(code).description,
            ),
            status_code=code,
        )

    await session.commit()

    logger.info("token revoked id=%s", token_id)
    return RedirectResponse("/tokens", status_code=303)
