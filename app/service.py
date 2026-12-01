"""Application service: owns the de-identified record set and its cached
analysis, and orchestrates queries, classification and the officer feedback
loop. All API handlers go through ``GrievanceService``."""

from __future__ import annotations

import statistics
import threading
from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import Any

from .analytics import Analysis, Cluster, analyze, near_duplicates, week_start
from .audit import AuditEvent, AuditLog
from .classifier import classify, evaluate
from .config import Settings
from .errors import CapacityError, NotFoundError
from .geo import DISTRICTS, coordinates
from .impact import intervention_impact
from .officer import OfficerLog
from .records import Grievance, RawGrievance, build_record
from .redaction import redact
from .repository import Repository
from .summarizer import DISCLAIMER, Summarizer
from .taxonomy import CATEGORIES, CATEGORY_BY_CODE, OTHER, as_dict, root_cause
from .textproc import detect_language, shingles

__all__ = ["CapacityError", "GrievanceService", "NotFoundError"]


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 3) if denominator else 0.0


def _block_row(
    district: str, block: str, items: list[Grievance], top: Cluster | None, alert: bool
) -> dict[str, Any]:
    lat, lon = coordinates(district, block) or (0.0, 0.0)
    rc = root_cause(top.category, top.root_cause) if top else None
    return {
        "district": district,
        "block": block,
        "lat": lat,
        "lon": lon,
        "count": len(items),
        "repeat_rate": _ratio(sum(g.is_repeat for g in items), len(items)),
        "top_cluster_id": top.id if top else None,
        "top_cluster_score": top.score if top else 0.0,
        "top_root_cause_en": rc.label_en if rc else None,
        "top_root_cause_hi": rc.label_hi if rc else None,
        "alert": alert,
    }


class GrievanceService:  # pylint: disable=too-many-instance-attributes  # facade
    """Facade over the de-identified record set, its analysis and officer workflows."""

    def __init__(
        self, settings: Settings, repository: Repository, audit: AuditLog, summarizer: Summarizer
    ) -> None:
        """Wire dependencies; analysis starts empty until ``ingest`` is called."""
        self.settings = settings
        self.repo = repository
        self.audit = audit
        self.summarizer = summarizer
        self.officers = OfficerLog(repository, audit, settings.max_officer_docs)
        self._lock = threading.RLock()
        self._records: list[Grievance] = []
        self._redactions: Counter[str] = Counter()
        self._analysis: Analysis = analyze([], window_days=1, threshold=1, min_cluster_size=1)
        self._version = 0
        self._metrics_cache: tuple[int, dict[str, Any]] | None = None

    # ------------------------------------------------------------------ data
    @property
    def analysis(self) -> Analysis:
        """The latest analysis snapshot (replaced atomically on change)."""
        return self._analysis

    def _reanalyze(self) -> None:
        self._analysis = analyze(
            self._records,
            window_days=self.settings.repeat_window_days,
            threshold=self.settings.near_duplicate_threshold,
            min_cluster_size=self.settings.min_cluster_size,
        )
        self._version += 1

    def ingest(self, items: Iterable[RawGrievance]) -> dict[str, Any]:
        """Redact, classify and add grievances, then refresh analytics."""
        added: Counter[str] = Counter()
        batch = list(items)
        with self._lock:
            if len(self._records) + len(batch) > self.settings.max_records:
                raise CapacityError(
                    f"record limit of {self.settings.max_records} would be exceeded"
                )
            for item in batch:
                record_id = f"G{len(self._records) + 1:06d}"
                record, redactions = build_record(record_id, item, self.settings.hash_salt)
                self._records.append(record)
                added["records"] += 1
                for key, n in redactions.items():
                    added[f"redacted_{key.lower()}"] += n
                    self._redactions[key] += n
            self._reanalyze()
        self.audit.record(
            AuditEvent(
                "ingest",
                f"{added['records']} records",
                "system",
                "ingest",
                output_payload=dict(added),
            )
        )
        return {"ingested": added["records"], "redactions": dict(added), "version": self._version}

    # --------------------------------------------------------------- filters
    @staticmethod
    def _match(
        department: str | None, district: str | None, item_department: str, item_district: str
    ) -> bool:
        return (not department or item_department == department) and (
            not district or item_district == district
        )

    def _records_for(self, department: str | None, district: str | None) -> list[Grievance]:
        return [
            g for g in self._records if self._match(department, district, g.department, g.district)
        ]

    def _clusters_for(self, department: str | None, district: str | None) -> list[Cluster]:
        return [
            c
            for c in self._analysis.clusters.values()
            if self._match(department, district, c.department, c.district)
        ]

    # ------------------------------------------------------------- read API
    def meta(self) -> dict[str, Any]:
        """Taxonomy, pilot geography, departments and deployment mode for the UI."""
        return {
            "as_of": self._analysis.as_of.isoformat(),
            "shadow_mode": self.settings.shadow_mode,
            "gemini_enabled": self.settings.gemini_enabled,
            "summary_model": self.summarizer.model_name,
            "storage_backend": self.repo.backend,
            "districts": {d: sorted(b) for d, b in DISTRICTS.items()},
            "departments": sorted({c.department for c in CATEGORIES}),
            "categories": [as_dict(c) for c in (*CATEGORIES, OTHER)],
            "disclaimer": DISCLAIMER,
        }

    def overview(
        self, department: str | None = None, district: str | None = None
    ) -> dict[str, Any]:
        """Headline KPIs, success measures and the weekly trend for a filter."""
        with self._lock:
            records = self._records_for(department, district)
            clusters = self._clusters_for(department, district)
            alerts = self.alerts(department, district)
        detect_days = [int(a["days_to_detect"]) for a in alerts]
        return {
            "as_of": self._analysis.as_of.isoformat(),
            **self._quality_rates(records),
            "clusters": len(clusters),
            "active_alerts": len(alerts),
            "median_days_to_detect": statistics.median(detect_days) if detect_days else None,
            "languages": dict(Counter(g.language for g in records)),
            "redactions": dict(self._redactions),
            **self._weekly_series(records),
            "classification_macro_f1": self.classification_metrics()["macro_f1"],
            **self.officers.metrics(),
        }

    def _quality_rates(self, records: list[Grievance]) -> dict[str, Any]:
        """Headline resolution-quality rates for a set of grievances."""
        closed = [g for g in records if g.closed_at is not None]
        as_of = self._analysis.as_of
        return {
            "total": len(records),
            "open": len(records) - len(closed),
            "repeat_rate": _ratio(sum(g.is_repeat for g in records), len(records)),
            "reopen_rate": _ratio(sum(g.reopened for g in closed), len(closed)),
            "closure_without_fix_rate": _ratio(
                sum(g.repeated_after_closure for g in closed), len(closed)
            ),
            "sla_breach_rate": _ratio(sum(g.breached_sla(as_of) for g in records), len(records)),
        }

    def _weekly_series(self, records: list[Grievance]) -> dict[str, Any]:
        """Weekly complaint counts and repeat rate (the repeat-rate success measure)."""
        weeks = self._analysis.weeks
        index = {w: i for i, w in enumerate(weeks)}
        totals, repeats = [0] * len(weeks), [0] * len(weeks)
        for g in records:
            wi = index[week_start(g.created_at)]
            totals[wi] += 1
            repeats[wi] += g.is_repeat
        return {
            "weeks": [w.isoformat() for w in weeks],
            "weekly_total": totals,
            "weekly_repeat_rate": [_ratio(r, t) for r, t in zip(repeats, totals, strict=True)],
        }

    def clusters(
        self, department: str | None = None, district: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Clusters for a filter, highest priority first."""
        with self._lock:
            ranked = sorted(
                self._clusters_for(department, district), key=lambda c: (-c.score, c.id)
            )
        return [self._cluster_brief(c) for c in ranked[:limit]]

    @staticmethod
    def _cluster_brief(cluster: Cluster) -> dict[str, Any]:
        data = cluster.to_dict()
        data.pop("weekly")
        return data

    def _get_cluster(self, cluster_id: str) -> Cluster:
        cluster = self._analysis.clusters.get(cluster_id)
        if cluster is None:
            raise NotFoundError(cluster_id)
        return cluster

    def cluster_detail(self, cluster_id: str) -> dict[str, Any]:
        """One cluster with its weekly series, samples, reviews and interventions."""
        with self._lock:
            cluster = self._get_cluster(cluster_id)
            by_id = self._analysis.by_id
            samples = [by_id[i] for i in cluster.grievance_ids[:8]]
            reviews = self.officers.reviews(cluster_id)
            interventions = [i for i in self.list_interventions() if i["cluster_id"] == cluster_id]
        return {
            **cluster.to_dict(),
            "weeks": [w.isoformat() for w in self._analysis.weeks],
            "samples": [
                {
                    "id": g.id,
                    "date": g.created_at.isoformat(),
                    "language": g.language,
                    "text": g.text,
                    "status": g.status,
                    "repeat": g.is_repeat,
                    "repeat_reason": g.repeat_reason,
                }
                for g in samples
            ],
            "reviews": reviews,
            "interventions": interventions,
        }

    def summary(self, cluster_id: str) -> dict[str, Any]:
        """Explainable summary for a cluster (Gemini or template); audited."""
        with self._lock:
            cluster = self._get_cluster(cluster_id)
            data = cluster.to_dict()
            samples = [self._analysis.by_id[i].text for i in cluster.grievance_ids[:5]]
            cache_key = f"{cluster_id}@{self._version}"
        result = self.summarizer.summarize(data, samples, cache_key)
        self.audit.record(
            AuditEvent(
                "summary",
                cluster_id,
                "system",
                result["model"],
                input_payload={"cluster": data, "samples": samples},
                output_payload=result,
            )
        )
        return result

    def alerts(
        self, department: str | None = None, district: str | None = None
    ) -> list[dict[str, Any]]:
        """Active emerging-issue alerts for a filter."""
        return [
            a
            for a in self._analysis.alerts
            if self._match(department, district, str(a["department"]), str(a["district"]))
        ]

    def map_data(self, department: str | None = None) -> list[dict[str, Any]]:
        """Block-level aggregates for the geospatial view (never point data)."""
        with self._lock:
            records = self._records_for(department, None)
            clusters = self._clusters_for(department, None)
        per_block: dict[tuple[str, str], list[Grievance]] = {}
        for g in records:
            per_block.setdefault((g.district, g.block), []).append(g)
        top_cluster: dict[tuple[str, str], Cluster] = {}
        for c in clusters:
            key = (c.district, c.block)
            if key not in top_cluster or c.score > top_cluster[key].score:
                top_cluster[key] = c
        alert_blocks = {(a["district"], a["block"]) for a in self.alerts(department)}
        return [
            _block_row(
                district,
                block,
                per_block.get((district, block), []),
                top_cluster.get((district, block)),
                (district, block) in alert_blocks,
            )
            for district, blocks in DISTRICTS.items()
            for block in blocks
        ]

    # ------------------------------------------------------- classification
    def classify_text(self, text: str, district: str | None, block: str | None) -> dict[str, Any]:
        """Redact and classify one complaint and list likely earlier repeats."""
        clean, redactions = redact(text)
        result = classify(clean)
        category = CATEGORY_BY_CODE[result.category]
        rc = root_cause(result.category, result.root_cause)
        sig = shingles(clean)
        with self._lock:
            candidates = [
                g
                for g in self._records
                if g.category == result.category
                and (not district or g.district == district)
                and (not block or g.block == block)
            ]
            matches = near_duplicates(sig, candidates, self.settings.near_duplicate_threshold)
        return {
            "redacted_text": clean,
            "redactions": redactions,
            "language": detect_language(clean),
            "category": result.category,
            "category_label_en": category.label_en,
            "category_label_hi": category.label_hi,
            "department": category.department,
            "sla_days": category.sla_days,
            "root_cause": result.root_cause,
            "root_cause_label_en": rc.label_en,
            "root_cause_label_hi": rc.label_hi,
            "confidence": result.confidence,
            "evidence_terms": list(result.category_terms),
            "root_cause_terms": list(result.root_cause_terms),
            "likely_repeat_of": [
                {
                    "id": g.id,
                    "similarity": round(score, 3),
                    "date": g.created_at.isoformat(),
                    "district": g.district,
                    "block": g.block,
                    "text": g.text,
                }
                for score, g in matches
            ],
        }

    def classification_metrics(self) -> dict[str, Any]:
        """F1 report on labelled history; cached until the data changes."""
        with self._lock:
            if self._metrics_cache is None or self._metrics_cache[0] != self._version:
                pairs = [(g.label, g.predicted) for g in self._records if g.label]
                self._metrics_cache = (self._version, evaluate(pairs))
            return self._metrics_cache[1]

    # ------------------------------------------------- officer feedback loop
    def add_review(
        self,
        cluster_id: str,
        decision: str,
        corrected_root_cause: str | None,
        reviewer_role: str,
        note: str,
    ) -> dict[str, Any]:
        """Record an officer's verdict; a correction relabels the cluster and re-runs analytics."""
        with self._lock:
            cluster = self._get_cluster(cluster_id)
            if corrected_root_cause:
                valid = {rc.code for rc in CATEGORY_BY_CODE[cluster.category].root_causes}
                if corrected_root_cause not in valid:
                    raise ValueError("corrected_root_cause is not valid for this category")
            review = self.officers.add_review(
                cluster_id, decision, corrected_root_cause, reviewer_role, note
            )
            relabelled = 0
            if decision == "reject" and corrected_root_cause:
                for gid in cluster.grievance_ids:
                    self._analysis.by_id[gid].root_cause = corrected_root_cause
                relabelled = len(cluster.grievance_ids)
                self._reanalyze()
        return {**review, "relabelled_records": relabelled}

    def list_reviews(self) -> list[dict[str, Any]]:
        """All officer reviews."""
        return self.officers.reviews()

    # ---------------------------------------------------- interventions
    def add_intervention(
        self, cluster_id: str, action: str, owner_role: str, start_date: date, due_date: date
    ) -> dict[str, Any]:
        """Plan an intervention for a cluster; returns it with impact."""
        with self._lock:
            cluster = self._get_cluster(cluster_id)
            key = {
                "cluster_id": cluster_id,
                "district": cluster.district,
                "block": cluster.block,
                "category": cluster.category,
                "root_cause": cluster.root_cause,
            }
            doc = self.officers.add_intervention(key, action, owner_role, start_date, due_date)
        return self._with_impact(doc)

    def update_intervention(self, intervention_id: str, status: str, note: str) -> dict[str, Any]:
        """Change an intervention's status; returns it with impact."""
        with self._lock:
            updated = self.officers.update_intervention(intervention_id, status, note)
        return self._with_impact(updated)

    def list_interventions(self) -> list[dict[str, Any]]:
        """All interventions, each with before/after impact."""
        return [self._with_impact(doc) for doc in self.officers.interventions()]

    def _with_impact(self, doc: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            impact = intervention_impact(self._records, doc, self._analysis.as_of)
        return {**doc, "impact": impact}
