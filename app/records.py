"""Internal, de-identified grievance record and the ingest pipeline."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from datetime import date

from .classifier import assign_root_cause, classify
from .redaction import redact
from .taxonomy import CATEGORY_BY_CODE
from .textproc import detect_language, normalize, shingles


@dataclass
class Grievance:
    """A single de-identified grievance plus derived analytics fields."""

    id: str
    text: str  # always redacted
    district: str
    block: str
    created_at: date
    closed_at: date | None
    status: str  # "open" | "closed"
    reopened: bool
    citizen_hash: str | None
    satisfaction: int | None
    label: str | None  # category supplied by the source system, if any
    # Derived at ingest
    language: str = "en"
    predicted: str = "other"
    category: str = "other"
    root_cause: str = "unclassified"
    shingles: frozenset[str] = field(default_factory=frozenset, repr=False)
    # Derived by analytics
    is_repeat: bool = False
    repeat_of: str | None = None
    repeat_reason: str | None = None
    repeated_after_closure: bool = False

    @property
    def department(self) -> str:
        return CATEGORY_BY_CODE[self.category].department

    @property
    def resolution_days(self) -> int | None:
        return (self.closed_at - self.created_at).days if self.closed_at else None

    def breached_sla(self, as_of: date) -> bool:
        """Closed after the service standard, or still open beyond it."""
        sla = CATEGORY_BY_CODE[self.category].sla_days
        end = self.closed_at or as_of
        return (end - self.created_at).days > sla


def hash_citizen(reference: str, salt: str) -> str:
    """Keyed hash of a complainant reference: linkable, not reversible."""
    digest = hmac.new(salt.encode(), reference.strip().lower().encode(), hashlib.sha256)
    return digest.hexdigest()[:20]


def build_record(
    *,
    record_id: str,
    text: str,
    district: str,
    block: str,
    created_at: date,
    closed_at: date | None,
    status: str,
    reopened: bool,
    citizen_hash: str | None,
    satisfaction: int | None,
    label: str | None,
) -> tuple[Grievance, dict[str, int]]:
    """Redact, classify and enrich one grievance. Returns (record, redactions)."""
    clean, redactions = redact(text)
    result = classify(clean)
    category = label if label in CATEGORY_BY_CODE else result.category
    if category == result.category:
        rc = result.root_cause
    else:
        rc, _ = assign_root_cause(normalize(clean), category)
    record = Grievance(
        id=record_id,
        text=clean,
        district=district,
        block=block,
        created_at=created_at,
        closed_at=closed_at,
        status=status,
        reopened=reopened,
        citizen_hash=citizen_hash,
        satisfaction=satisfaction,
        label=label if label in CATEGORY_BY_CODE else None,
        language=detect_language(clean),
        predicted=result.category,
        category=category,
        root_cause=rc,
        shingles=shingles(clean),
    )
    return record, redactions
