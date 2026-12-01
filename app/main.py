"""FastAPI application: REST API + static officer dashboard."""

from __future__ import annotations

import hmac
import logging
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .audit import AuditLog
from .config import Settings, get_settings
from .errors import CapacityError, NotFoundError
from .repository import create_repository
from .sample_data import RawGrievance, generate
from .schemas import (
    ClassifyRequest,
    IngestRequest,
    InterventionIn,
    InterventionUpdate,
    ReviewIn,
)
from .security import SecurityMiddleware
from .service import GrievanceService
from .summarizer import Summarizer

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")
logger = logging.getLogger(__name__)
STATIC_DIR = FilePath(__file__).resolve().parent.parent / "static"

Department = Annotated[str | None, Query(max_length=80)]
District = Annotated[str | None, Query(max_length=40)]
ClusterId = Annotated[str, Path(max_length=160, pattern=r"^[a-z0-9_\-]+$")]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory (tests pass their own settings)."""
    settings = settings or get_settings()
    service = GrievanceService(
        settings,
        create_repository(settings.firestore_enabled, settings.gcp_project),
        AuditLog(),
        Summarizer(settings),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.seed_sample_data and not service.analysis.clusters:
            service.ingest(generate())
        yield

    app = FastAPI(
        title="Grievance Root-Cause Intelligence",
        version=__version__,
        description="Repeat-complaint prevention analytics for CM Helpline 181 (decision support only).",
        lifespan=lifespan,
    )
    app.state.service = service
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(SecurityMiddleware, max_body_bytes=settings.max_body_bytes,
                       rate_limit_per_minute=settings.rate_limit_per_minute)

    @app.exception_handler(NotFoundError)
    async def _not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": f"Not found: {exc}"}, status_code=404)

    @app.exception_handler(CapacityError)
    async def _capacity(_: Request, exc: CapacityError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=507)

    @app.exception_handler(ValueError)
    async def _bad_value(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        """Last-resort handler: log the traceback with an id; never leak messages or stack traces."""
        error_id = uuid.uuid4().hex[:12]
        logger.error("Unhandled error %s on %s %s", error_id, request.method, request.url.path, exc_info=exc)
        return JSONResponse(
            {"detail": "Internal server error", "error_id": error_id, "error_type": type(exc).__name__},
            status_code=500,
        )

    # ------------------------------------------------------------- health
    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    # --------------------------------------------------------------- read
    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        return service.meta()

    @app.get("/api/overview")
    def overview(department: Department = None, district: District = None) -> dict[str, Any]:
        return service.overview(department, district)

    @app.get("/api/clusters")
    def clusters(department: Department = None, district: District = None,
                 limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
        return service.clusters(department, district, limit)

    @app.get("/api/clusters/{cluster_id}")
    def cluster_detail(cluster_id: ClusterId) -> dict[str, Any]:
        return service.cluster_detail(cluster_id)

    @app.post("/api/clusters/{cluster_id}/summary")
    def cluster_summary(cluster_id: ClusterId) -> dict[str, Any]:
        return service.summary(cluster_id)

    @app.get("/api/alerts")
    def alerts(department: Department = None, district: District = None) -> list[dict[str, Any]]:
        return service.alerts(department, district)

    @app.get("/api/map")
    def map_data(department: Department = None) -> list[dict[str, Any]]:
        return service.map_data(department)

    @app.get("/api/metrics/classification")
    def classification_metrics() -> dict[str, Any]:
        return service.classification_metrics()

    @app.get("/api/audit")
    def audit(limit: Annotated[int, Query(ge=1, le=500)] = 50) -> dict[str, Any]:
        return {"chain_valid": service.audit.verify(), "entries": service.audit.entries(limit)}

    # -------------------------------------------------------------- write
    @app.post("/api/classify")
    def classify(body: ClassifyRequest) -> dict[str, Any]:
        return service.classify_text(body.text, body.district, body.block)

    @app.post("/api/grievances", status_code=201)
    def ingest(body: IngestRequest,
               authorization: Annotated[str | None, Header(max_length=200)] = None) -> dict[str, Any]:
        """Bulk ingest of de-identified records; requires the INGEST_TOKEN bearer token."""
        expected = settings.ingest_token
        supplied = (authorization or "").removeprefix("Bearer ").strip()
        if not expected:
            raise HTTPException(status_code=403, detail="Bulk ingest is disabled on this deployment")
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="Invalid ingest token")
        return service.ingest(
            RawGrievance(g.text, g.district, g.block, g.created_at, g.closed_at, g.status,
                         g.reopened, g.citizen_ref, g.satisfaction, g.category)
            for g in body.grievances
        )

    @app.get("/api/reviews")
    def reviews() -> list[dict[str, Any]]:
        return service.list_reviews()

    @app.post("/api/reviews", status_code=201)
    def add_review(body: ReviewIn) -> dict[str, Any]:
        return service.add_review(body.cluster_id, body.decision, body.corrected_root_cause,
                                  body.reviewer_role, body.note)

    @app.get("/api/interventions")
    def interventions() -> list[dict[str, Any]]:
        return service.list_interventions()

    @app.post("/api/interventions", status_code=201)
    def add_intervention(body: InterventionIn) -> dict[str, Any]:
        return service.add_intervention(body.cluster_id, body.action, body.owner_role,
                                        body.start_date, body.due_date)

    @app.patch("/api/interventions/{intervention_id}")
    def update_intervention(
        intervention_id: Annotated[str, Path(max_length=40, pattern=r"^[a-f0-9]+$")],
        body: InterventionUpdate,
    ) -> dict[str, Any]:
        return service.update_intervention(intervention_id, body.status, body.note)

    # ---------------------------------------------------------------- UI
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
