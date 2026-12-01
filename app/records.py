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


@dataclass(frozen=True)
class RawGrievance:  # pylint: disable=too-many-instance-attributes  # flat source record
    """One grievance as exported by the source system, before redaction and enrichment."""

    text: str
    district: str
    block: str
    created_at: date
    closed_at: date | None
    status: str
    reopened: bool
    citizen_ref: str | None
    satisfaction: int | None
    category: str | None


@dataclass
class Grievance:  # pylint: disable=too-many-instance-attributes  # flat analytics record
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
        """Department responsible for this grievance's category."""
        return CATEGORY_BY_CODE[self.category].department

    @property
    def resolution_days(self) -> int | None:
        """Days from filing to closure, or None while open."""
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


def _effective_labels(clean_text: str, source_label: str | None) -> tuple[str, str, str]:
    """(predicted category, effective category, root cause) for a redacted text.

    A valid category from the source system wins over the model's prediction;
    the root cause is then looked up within the effective category.
    """
    result = classify(clean_text)
    if source_label not in CATEGORY_BY_CODE or source_label == result.category:
        return result.category, result.category, result.root_cause
    root, _ = assign_root_cause(normalize(clean_text), source_label)
    return result.category, source_label, root


def build_record(record_id: str, raw: RawGrievance, salt: str) -> tuple[Grievance, dict[str, int]]:
    """Redact, classify and enrich one grievance. Returns (record, redaction counts)."""
    clean, redactions = redact(raw.text)
    predicted, category, root = _effective_labels(clean, raw.category)
    record = Grievance(
        id=record_id,
        text=clean,
        district=raw.district,
        block=raw.block,
        created_at=raw.created_at,
        closed_at=raw.closed_at,
        status=raw.status,
        reopened=raw.reopened,
        citizen_hash=hash_citizen(raw.citizen_ref, salt) if raw.citizen_ref else None,
        satisfaction=raw.satisfaction,
        label=raw.category if raw.category in CATEGORY_BY_CODE else None,
        language=detect_language(clean),
        predicted=predicted,
        category=category,
        root_cause=root,
        shingles=shingles(clean),
    )
    return record, redactions
