from pathlib import Path
from http import HTTPStatus

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from sqlalchemy.ext.asyncio import AsyncSession

from link.settings import get_settings
from link.db import get_session
from link.services import ResolveState, resolve_link
from link.web import AdminRequired, router as web_router, templates
from link.api import router as api_router

STATIC_DIR = Path(__file__).parent / "static"
ASSETS_DIR = Path(__file__).parent / "assets"


class TokenHTTPSGuard(BaseHTTPMiddleware):
    def __init__(self, app, require_https: bool):
        super().__init__(app)
        self.require_https = require_https

    async def dispatch(self, request: Request, call_next):
        if self.require_https and request.url.scheme != "https":
            auth = request.headers.get("authorization", "")

            if auth.lower().startswith("bearer "):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Bearer tokens require HTTPS"},
                )

        return await call_next(request)


def create_app() -> FastAPI:
    settings = get_settings()
    settings.require_admin_username()
    settings.require_admin_password_hash()
    settings.require_secret_key()

    app = FastAPI(
        title="link", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None
    )

    app.add_middleware(TokenHTTPSGuard, require_https=settings.https_only)

    @app.exception_handler(AdminRequired)
    async def admin_required(_request: Request, _exc: AdminRequired):
        return RedirectResponse("/", status_code=303)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
    app.include_router(web_router)
    app.include_router(api_router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)

        defaults = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        }

        for key, value in defaults.items():
            if key not in response.headers:
                response.headers[key] = value

        return response

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/{code}")
    async def redirect(
        code: str, request: Request, session: AsyncSession = Depends(get_session)
    ):
        url, state = await resolve_link(session, code)

        if state is ResolveState.OK:
            return RedirectResponse(
                url,
                status_code=302,
                headers={"cache-control": "no-store"},
            )

        if state is ResolveState.GONE:
            code = 410
            return templates.TemplateResponse(
                request,
                "error.html",
                {
                    "request": request,
                    "code": code,
                    "status": HTTPStatus(code).description,
                },
                status_code=code,
            )

        code = 404
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "request": request,
                "code": code,
                "status": HTTPStatus(code).description,
            },
            status_code=code,
        )

    return app
