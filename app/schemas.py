"""Pydantic request models: strict validation at the API boundary."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .geo import is_valid_location
from .taxonomy import CATEGORY_BY_CODE

_ROLE_PATTERN = r"^[A-Za-zऀ-ॿ ,.&()/\-]{2,80}$"


class StrictModel(BaseModel):
    """Base model: unknown fields are rejected and strings are trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ClassifyRequest(StrictModel):
    """One complaint to redact, classify and check for earlier repeats."""

    text: str = Field(min_length=3, max_length=2000)
    district: str | None = Field(default=None, max_length=40)
    block: str | None = Field(default=None, max_length=40)


class GrievanceIn(StrictModel):
    """One de-identified grievance from a source system (CM Helpline export)."""

    text: str = Field(min_length=3, max_length=2000)
    district: str = Field(max_length=40)
    block: str = Field(max_length=40)
    created_at: date
    closed_at: date | None = None
    status: Literal["open", "closed"] = "open"
    reopened: bool = False
    citizen_ref: str | None = Field(
        default=None, max_length=64, description="Hashed server-side, never stored"
    )
    satisfaction: int | None = Field(default=None, ge=1, le=5)
    category: str | None = Field(default=None, max_length=40)
    source: Literal["typed", "speech_transcript"] = "typed"
    speech_consent: bool = Field(
        default=False,
        description="Required for speech transcripts: STT only where the caller consented",
    )

    @model_validator(mode="after")
    def _speech_needs_consent(self) -> GrievanceIn:
        if self.source == "speech_transcript" and not self.speech_consent:
            raise ValueError("speech transcripts are accepted only with recorded caller consent")
        return self

    @model_validator(mode="after")
    def _known_location(self) -> GrievanceIn:
        if not is_valid_location(self.district, self.block):
            raise ValueError("district/block is not part of the pilot geography")
        return self

    @model_validator(mode="after")
    def _consistent_closure(self) -> GrievanceIn:
        if self.closed_at and self.closed_at < self.created_at:
            raise ValueError("closed_at cannot be before created_at")
        if self.status == "closed" and self.closed_at is None:
            raise ValueError("closed grievances need closed_at")
        return self

    @model_validator(mode="after")
    def _known_category(self) -> GrievanceIn:
        if self.category and self.category not in CATEGORY_BY_CODE:
            raise ValueError("unknown category code")
        return self


class IngestRequest(StrictModel):
    """A batch of de-identified grievances (at most 2,000 per request)."""

    grievances: list[GrievanceIn] = Field(min_length=1, max_length=2000)


class ReviewIn(StrictModel):
    """Officer feedback on a suggested root cause (human-in-the-loop)."""

    cluster_id: str = Field(min_length=3, max_length=160, pattern=r"^[a-z0-9_\-]+$")
    decision: Literal["accept", "reject", "needs_more_data"]
    corrected_root_cause: str | None = Field(default=None, max_length=40, pattern=r"^[a-z_]+$")
    reviewer_role: str = Field(min_length=2, max_length=80, pattern=_ROLE_PATTERN)
    note: str = Field(default="", max_length=500)


class InterventionIn(StrictModel):
    """A preventive intervention planned for a root-cause cluster."""

    cluster_id: str = Field(min_length=3, max_length=160, pattern=r"^[a-z0-9_\-]+$")
    action: str = Field(min_length=5, max_length=500)
    owner_role: str = Field(min_length=2, max_length=80, pattern=_ROLE_PATTERN)
    start_date: date
    due_date: date

    @model_validator(mode="after")
    def _dates(self) -> InterventionIn:
        if self.due_date < self.start_date:
            raise ValueError("due_date cannot be before start_date")
        return self


class InterventionUpdate(StrictModel):
    """A status change in the intervention lifecycle."""

    status: Literal["planned", "in_progress", "done", "dropped"]
    note: str = Field(default="", max_length=500)


class SummaryRequest(StrictModel):
    """Preferred language for a cluster summary."""

    language: Literal["en", "hi"] = "en"
