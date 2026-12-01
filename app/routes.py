"""REST API routes. Handlers are thin: validation lives in ``schemas``, logic in ``service``."""

from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request

from . import __version__
from .config import Settings
from .records import RawGrievance
from .schemas import ClassifyRequest, IngestRequest, InterventionIn, InterventionUpdate, ReviewIn
from .service import GrievanceService

Department = Annotated[str | None, Query(max_length=80)]
District = Annotated[str | None, Query(max_length=40)]
ClusterId = Annotated[str, Path(max_length=160, pattern=r"^[a-z0-9_\-]+$")]
InterventionId = Annotated[str, Path(max_length=40, pattern=r"^[a-f0-9]+$")]
Authorization = Annotated[str | None, Header(max_length=200)]


def get_service(request: Request) -> GrievanceService:
    """The application's single service instance (created in ``create_app``)."""
    service: GrievanceService = request.app.state.service
    return service


def get_settings(request: Request) -> Settings:
    """The settings the application was created with."""
    settings: Settings = request.app.state.settings
    return settings


Service = Annotated[GrievanceService, Depends(get_service)]
AppSettings = Annotated[Settings, Depends(get_settings)]

router = APIRouter()


# ------------------------------------------------------------------ health
@router.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "version": __version__}


# -------------------------------------------------------------------- read
@router.get("/api/meta")
def meta(service: Service) -> dict[str, Any]:
    """Taxonomy, pilot geography, departments and deployment mode."""
    return service.meta()


@router.get("/api/overview")
def overview(
    service: Service, department: Department = None, district: District = None
) -> dict[str, Any]:
    """Headline KPIs, success measures and the weekly trend."""
    return service.overview(department, district)


@router.get("/api/clusters")
def clusters(
    service: Service,
    department: Department = None,
    district: District = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """Root-cause clusters ranked by explainable priority score."""
    return service.clusters(department, district, limit)


@router.get("/api/clusters/{cluster_id}")
def cluster_detail(service: Service, cluster_id: ClusterId) -> dict[str, Any]:
    """One cluster with weekly series, redacted samples, reviews and interventions."""
    return service.cluster_detail(cluster_id)


@router.post("/api/clusters/{cluster_id}/summary")
def cluster_summary(service: Service, cluster_id: ClusterId) -> dict[str, Any]:
    """Explainable bilingual summary (Gemini, or template fallback); audited."""
    return service.summary(cluster_id)


@router.get("/api/alerts")
def alerts(
    service: Service, department: Department = None, district: District = None
) -> list[dict[str, Any]]:
    """Active emerging-issue alerts."""
    return service.alerts(department, district)


@router.get("/api/map")
def map_data(service: Service, department: Department = None) -> list[dict[str, Any]]:
    """Block-level aggregates for the map (never individual locations)."""
    return service.map_data(department)


@router.get("/api/metrics/classification")
def classification_metrics(service: Service) -> dict[str, Any]:
    """Per-class and macro F1 on labelled history."""
    return service.classification_metrics()


@router.get("/api/audit")
def audit(service: Service, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> dict[str, Any]:
    """Recent audit entries and whether the hash chain verifies."""
    return {"chain_valid": service.audit.verify(), "entries": service.audit.entries(limit)}


# ------------------------------------------------------------------- write
@router.post("/api/classify")
def classify(service: Service, body: ClassifyRequest) -> dict[str, Any]:
    """Redact and classify one complaint and find likely earlier repeats."""
    return service.classify_text(body.text, body.district, body.block)


def _require_ingest_token(settings: Settings, authorization: str | None) -> None:
    expected = settings.ingest_token
    if not expected:
        raise HTTPException(status_code=403, detail="Bulk ingest is disabled on this deployment")
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid ingest token")


@router.post("/api/grievances", status_code=201)
def ingest(
    service: Service,
    settings: AppSettings,
    body: IngestRequest,
    authorization: Authorization = None,
) -> dict[str, Any]:
    """Bulk ingest of de-identified records; requires the INGEST_TOKEN bearer token."""
    _require_ingest_token(settings, authorization)
    return service.ingest(
        RawGrievance(
            g.text,
            g.district,
            g.block,
            g.created_at,
            g.closed_at,
            g.status,
            g.reopened,
            g.citizen_ref,
            g.satisfaction,
            g.category,
        )
        for g in body.grievances
    )


@router.get("/api/reviews")
def reviews(service: Service) -> list[dict[str, Any]]:
    """All officer root-cause reviews."""
    return service.list_reviews()


@router.post("/api/reviews", status_code=201)
def add_review(service: Service, body: ReviewIn) -> dict[str, Any]:
    """Accept, reject/correct, or ask for more data on a suggested root cause."""
    return service.add_review(
        body.cluster_id, body.decision, body.corrected_root_cause, body.reviewer_role, body.note
    )


@router.get("/api/interventions")
def interventions(service: Service) -> list[dict[str, Any]]:
    """All interventions with before/after impact."""
    return service.list_interventions()


@router.post("/api/interventions", status_code=201)
def add_intervention(service: Service, body: InterventionIn) -> dict[str, Any]:
    """Plan a preventive intervention for a cluster."""
    return service.add_intervention(
        body.cluster_id, body.action, body.owner_role, body.start_date, body.due_date
    )


@router.patch("/api/interventions/{intervention_id}")
def update_intervention(
    service: Service, intervention_id: InterventionId, body: InterventionUpdate
) -> dict[str, Any]:
    """Move an intervention through planned → in progress → done (or dropped)."""
    return service.update_intervention(intervention_id, body.status, body.note)
