"""Officer workflow records: root-cause reviews and preventive interventions.

This module only stores, audits and summarises officer actions. Owners and
reviewers are *roles*; free text is redacted before it is stored.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from .audit import AuditEvent, AuditLog
from .errors import CapacityError, NotFoundError
from .redaction import redact
from .repository import Repository

REVIEWS = "reviews"
INTERVENTIONS = "interventions"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _ratio_or_none(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 3) if denominator else None


class OfficerLog:
    """Persists officer reviews and interventions with size limits and auditing."""

    def __init__(self, repository: Repository, audit: AuditLog, max_docs: int) -> None:
        self.repo = repository
        self.audit = audit
        self.max_docs = max_docs

    def _add(self, collection: str, doc: dict[str, Any]) -> None:
        if len(self.repo.list(collection)) >= self.max_docs:
            raise CapacityError(f"{collection} limit of {self.max_docs} reached")
        self.repo.add(collection, doc["id"], doc)

    # -------------------------------------------------------------- reviews
    def add_review(
        self,
        cluster_id: str,
        decision: str,
        corrected_root_cause: str | None,
        reviewer_role: str,
        note: str,
    ) -> dict[str, Any]:
        """Store an officer's verdict on a suggested root cause (note is redacted)."""
        review = {
            "id": _new_id(),
            "cluster_id": cluster_id,
            "decision": decision,
            "corrected_root_cause": corrected_root_cause,
            "reviewer_role": reviewer_role,
            "note": redact(note)[0],
            "created_at": _now(),
        }
        self._add(REVIEWS, review)
        self.audit.record(
            AuditEvent("review", cluster_id, reviewer_role, "officer", output_payload=review)
        )
        return review

    def reviews(self, cluster_id: str | None = None) -> list[dict[str, Any]]:
        """All reviews, optionally only those for one cluster."""
        items = self.repo.list(REVIEWS)
        return [r for r in items if cluster_id is None or r["cluster_id"] == cluster_id]

    # -------------------------------------------------------- interventions
    def add_intervention(
        self,
        cluster_key: dict[str, str],
        action: str,
        owner_role: str,
        start_date: date,
        due_date: date,
    ) -> dict[str, Any]:
        """Store a planned preventive intervention for a cluster (action is redacted)."""
        doc = {
            "id": _new_id(),
            **cluster_key,
            "action": redact(action)[0],
            "owner_role": owner_role,
            "start_date": start_date.isoformat(),
            "due_date": due_date.isoformat(),
            "status": "planned",
            "history": [{"status": "planned", "at": _now(), "note": ""}],
            "created_at": _now(),
        }
        self._add(INTERVENTIONS, doc)
        self.audit.record(
            AuditEvent(
                "intervention_created",
                cluster_key["cluster_id"],
                owner_role,
                "officer",
                output_payload=doc,
            )
        )
        return doc

    def update_intervention(self, intervention_id: str, status: str, note: str) -> dict[str, Any]:
        """Advance an intervention's status and append to its history."""
        current = next(
            (i for i in self.repo.list(INTERVENTIONS) if i["id"] == intervention_id), None
        )
        if current is None:
            raise NotFoundError(intervention_id)
        history = [
            *current.get("history", []),
            {"status": status, "at": _now(), "note": redact(note)[0]},
        ]
        updated = self.repo.update(
            INTERVENTIONS, intervention_id, {"status": status, "history": history}
        )
        if updated is None:
            raise NotFoundError(intervention_id)
        self.audit.record(
            AuditEvent(
                "intervention_updated",
                intervention_id,
                current["owner_role"],
                "officer",
                output_payload={"status": status},
            )
        )
        return updated

    def interventions(self) -> list[dict[str, Any]]:
        """All stored interventions, oldest first."""
        return self.repo.list(INTERVENTIONS)

    # -------------------------------------------------------------- metrics
    def metrics(self) -> dict[str, Any]:
        """Root-cause review acceptance and action closure rate (success measures)."""
        reviews = self.repo.list(REVIEWS)
        decided = [r for r in reviews if r["decision"] in {"accept", "reject"}]
        interventions = self.repo.list(INTERVENTIONS)
        active = [i for i in interventions if i["status"] != "dropped"]
        return {
            "reviews": len(reviews),
            "review_acceptance_rate": _ratio_or_none(
                sum(r["decision"] == "accept" for r in decided), len(decided)
            ),
            "interventions": len(interventions),
            "action_closure_rate": _ratio_or_none(
                sum(i["status"] == "done" for i in active), len(active)
            ),
        }
