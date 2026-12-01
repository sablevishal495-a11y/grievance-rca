"""FastAPI application factory: wires settings, services, middleware, routes and the dashboard."""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .audit import AuditLog
from .config import Settings, get_settings
from .errors import CapacityError, NotFoundError
from .repository import create_repository
from .routes import router
from .sample_data import generate
from .security import SecurityMiddleware
from .service import GrievanceService
from .summarizer import Summarizer

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")
logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


async def _not_found(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": f"Not found: {exc}"}, status_code=404)


async def _capacity(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=507)


async def _bad_value(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=422)


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    """Last-resort handler: log the traceback with an id; never leak messages or stack traces."""
    error_id = uuid.uuid4().hex[:12]
    logger.error(
        "Unhandled error %s on %s %s", error_id, request.method, request.url.path, exc_info=exc
    )
    return JSONResponse(
        {"detail": "Internal server error", "error_id": error_id, "error_type": type(exc).__name__},
        status_code=500,
    )


def _build_service(settings: Settings) -> GrievanceService:
    repository = create_repository(settings.firestore_enabled, settings.gcp_project)
    return GrievanceService(settings, repository, AuditLog(), Summarizer(settings))


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory (tests pass their own settings)."""
    settings = settings or get_settings()
    service = _build_service(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.seed_sample_data and not service.analysis.clusters:
            service.ingest(generate())
        yield

    application = FastAPI(
        title="Grievance Root-Cause Intelligence",
        version=__version__,
        description=(
            "Repeat-complaint prevention analytics for CM Helpline 181 (decision support only)."
        ),
        lifespan=lifespan,
    )
    application.state.service = service
    application.state.settings = settings
    application.add_middleware(GZipMiddleware, minimum_size=1024)
    application.add_middleware(
        SecurityMiddleware,
        max_body_bytes=settings.max_body_bytes,
        rate_limit_per_minute=settings.rate_limit_per_minute,
    )
    application.add_exception_handler(NotFoundError, _not_found)
    application.add_exception_handler(CapacityError, _capacity)
    application.add_exception_handler(ValueError, _bad_value)
    application.add_exception_handler(Exception, _unexpected)
    application.include_router(router)
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.add_api_route("/", _index, include_in_schema=False)
    return application


def _index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


app = create_app()
