from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.api.routes.commerce import redirect_router
from app.core.config import get_settings
from app.core.logging import configure_logging, new_request_id, request_id_var
from app.core.paths import ensure_runtime_dirs
from app.services.scheduler import start_scheduler, stop_scheduler
from app.services.sfx import ensure_default_sfx
from app.services.studio import start_studio_worker, stop_studio_worker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    ensure_runtime_dirs()
    ensure_default_sfx()
    start_scheduler()
    start_studio_worker()
    try:
        yield
    finally:
        stop_studio_worker()
        stop_scheduler()


def create_app() -> FastAPI:
    settings = get_settings()
    ensure_runtime_dirs()
    configure_logging(json_logs=settings.log_json)

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or new_request_id()
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        return response

    app.include_router(api_router)
    app.include_router(redirect_router)

    # Chi mount 3 thu muc media; khong mount PROJECT_ROOT vi se lo .env va ma nguon.
    app.mount("/media/out", StaticFiles(directory=str(settings.out_dir)), name="out")
    app.mount("/media/cache", StaticFiles(directory=str(settings.cache_dir)), name="cache")
    app.mount("/media/assets", StaticFiles(directory=str(settings.music_dir.parent)), name="assets")

    return app


app = create_app()
