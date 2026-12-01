"""Repeat-complaint detection, root-cause clustering, resolution-quality
signals and emerging-issue alerts.

Design notes
------------
* **Repeat detection** uses a blocking strategy: complaints are only compared
  inside the same (district, block, category) within a sliding
  ``repeat_window_days`` window, so cost is O(n * w) rather than O(n^2).
  A complaint is a repeat when an earlier one in its window came from the
  same (hashed) complainant, or is a near-duplicate by character-shingle
  Jaccard similarity (script-agnostic, so it works for Hindi and English).
* **Root-cause clusters** are (district, block, category, root cause).
  Each gets an explainable priority score: a weighted sum of named signals,
  every contribution reported back to the officer.
* **Alerts** flag weeks where volume is far above that cluster's own recent
  baseline (robust z-score with a variance floor).
"""

from __future__ import annotations

import statistics
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TypedDict

from .records import Grievance
from .taxonomy import CATEGORY_BY_CODE, root_cause
from .textproc import jaccard

SCORE_WEIGHTS: dict[str, float] = {
    "repeat_rate": 0.30,
    "closure_without_fix_rate": 0.15,
    "reopen_rate": 0.15,
    "sla_breach_rate": 0.15,
    "low_satisfaction_rate": 0.10,
    "volume": 0.15,
}

ClusterKey = tuple[str, str, str, str]


class Driver(TypedDict):
    """One named, weighted contribution to a cluster's priority score."""

    factor: str
    value: float
    weight: float
    contribution: float


def week_start(day: date) -> date:
    """Monday of the ISO week containing ``day``."""
    return day - timedelta(days=day.weekday())


def cluster_id(key: ClusterKey) -> str:
    """Stable, URL-safe cluster identifier."""
    return "--".join(part.lower().replace(" ", "_") for part in key)


@dataclass
class Cluster:
    id: str
    district: str
    block: str
    category: str
    root_cause: str
    grievance_ids: list[str]
    weekly: list[int]
    count: int = 0
    unique_complainants: int = 0
    repeat_count: int = 0
    reopen_count: int = 0
    closed_count: int = 0
    open_count: int = 0
    sla_breaches: int = 0
    rated: int = 0
    low_satisfaction: int = 0
    repeated_after_closure: int = 0
    median_resolution_days: float | None = None
    first_seen: date | None = None
    last_seen: date | None = None
    rates: dict[str, float] = field(default_factory=dict)
    score: float = 0.0
    drivers: list[Driver] = field(default_factory=list)

    @property
    def key(self) -> ClusterKey:
        return (self.district, self.block, self.category, self.root_cause)

    @property
    def department(self) -> str:
        return CATEGORY_BY_CODE[self.category].department

    def to_dict(self) -> dict[str, object]:
        category = CATEGORY_BY_CODE[self.category]
        rc = root_cause(self.category, self.root_cause)
        return {
            "id": self.id,
            "district": self.district,
            "block": self.block,
            "category": self.category,
            "category_label_en": category.label_en,
            "category_label_hi": category.label_hi,
            "department": category.department,
            "owner_role": category.owner_role,
            "sla_days": category.sla_days,
            "root_cause": self.root_cause,
            "root_cause_label_en": rc.label_en,
            "root_cause_label_hi": rc.label_hi,
            "recommended_intervention_en": rc.intervention_en,
            "recommended_intervention_hi": rc.intervention_hi,
            "count": self.count,
            "unique_complainants": self.unique_complainants,
            "repeat_count": self.repeat_count,
            "reopen_count": self.reopen_count,
            "closed_count": self.closed_count,
            "open_count": self.open_count,
            "sla_breaches": self.sla_breaches,
            "repeated_after_closure": self.repeated_after_closure,
            "median_resolution_days": self.median_resolution_days,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "rates": self.rates,
            "score": self.score,
            "drivers": self.drivers,
            "weekly": self.weekly,
        }


@dataclass
class Analysis:
    as_of: date
    weeks: list[date]
    clusters: dict[str, Cluster]
    alerts: list[dict[str, object]]
    by_id: dict[str, Grievance]


# --------------------------------------------------------------------------- #
# Repeat detection
# --------------------------------------------------------------------------- #
def mark_repeats(records: Sequence[Grievance], window_days: int, threshold: float) -> None:
    """Flag repeat complaints in place (see module docstring)."""
    windows: dict[tuple[str, str, str], deque[Grievance]] = defaultdict(deque)
    span = timedelta(days=window_days)
    for g in sorted(records, key=lambda r: (r.created_at, r.id)):
        g.is_repeat, g.repeat_of, g.repeat_reason = False, None, None
        g.repeated_after_closure = False
        window = windows[(g.district, g.block, g.category)]
        while window and window[0].created_at < g.created_at - span:
            window.popleft()
        for prev in reversed(window):  # most recent first
            if g.citizen_hash and prev.citizen_hash == g.citizen_hash:
                reason = "same_complainant"
            elif jaccard(g.shingles, prev.shingles) >= threshold:
                reason = "near_duplicate_text"
            else:
                continue
            g.is_repeat, g.repeat_of, g.repeat_reason = True, prev.id, reason
            if prev.closed_at is not None and prev.closed_at <= g.created_at:
                prev.repeated_after_closure = True
            break
        window.append(g)


def near_duplicates(
    shingle_set: frozenset[str], candidates: Iterable[Grievance], threshold: float, limit: int = 3
) -> list[tuple[float, Grievance]]:
    """Top near-duplicate candidates for a new complaint."""
    scored = [(jaccard(shingle_set, c.shingles), c) for c in candidates]
    scored = [s for s in scored if s[0] >= threshold]
    scored.sort(key=lambda s: (-s[0], s[1].id))
    return scored[:limit]


# --------------------------------------------------------------------------- #
# Clusters
# --------------------------------------------------------------------------- #
def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 3) if denominator else 0.0


def _score(cluster: Cluster, volume_reference: int) -> None:
    rates = {
        "repeat_rate": _rate(cluster.repeat_count, cluster.count),
        "closure_without_fix_rate": _rate(cluster.repeated_after_closure, cluster.closed_count),
        "reopen_rate": _rate(cluster.reopen_count, cluster.closed_count),
        "sla_breach_rate": _rate(cluster.sla_breaches, cluster.count),
        "low_satisfaction_rate": _rate(cluster.low_satisfaction, cluster.rated),
        "volume": round(min(1.0, cluster.count / volume_reference), 3),
    }
    drivers: list[Driver] = [
        Driver(factor=name, value=rates[name], weight=weight,
               contribution=round(100 * weight * rates[name], 1))
        for name, weight in SCORE_WEIGHTS.items()
    ]
    drivers.sort(key=lambda d: -d["contribution"])
    cluster.rates = rates
    cluster.drivers = drivers
    cluster.score = round(sum(d["contribution"] for d in drivers), 1)


def _make_cluster(key: ClusterKey, items: list[Grievance], week_index: dict[date, int],
                  as_of: date) -> Cluster:
    """Aggregate one group of grievances into a cluster (signals only, no score)."""
    weekly = [0] * len(week_index)
    for g in items:
        weekly[week_index[week_start(g.created_at)]] += 1
    resolution = [d for g in items if (d := g.resolution_days) is not None]
    rated = [g.satisfaction for g in items if g.satisfaction is not None]
    closed = sum(g.closed_at is not None for g in items)
    return Cluster(
        id=cluster_id(key),
        district=key[0],
        block=key[1],
        category=key[2],
        root_cause=key[3],
        grievance_ids=[g.id for g in sorted(items, key=lambda r: r.created_at, reverse=True)],
        weekly=weekly,
        count=len(items),
        unique_complainants=len({g.citizen_hash or g.id for g in items}),
        repeat_count=sum(g.is_repeat for g in items),
        reopen_count=sum(g.reopened for g in items),
        closed_count=closed,
        open_count=len(items) - closed,
        sla_breaches=sum(g.breached_sla(as_of) for g in items),
        rated=len(rated),
        low_satisfaction=sum(1 for s in rated if s <= 2),
        repeated_after_closure=sum(g.repeated_after_closure for g in items),
        median_resolution_days=statistics.median(resolution) if resolution else None,
        first_seen=min(g.created_at for g in items),
        last_seen=max(g.created_at for g in items),
    )


def build_clusters(
    records: Sequence[Grievance], weeks: list[date], as_of: date, min_size: int
) -> dict[str, Cluster]:
    """Group records into root-cause clusters and compute their signals."""
    groups: dict[ClusterKey, list[Grievance]] = defaultdict(list)
    for g in records:
        groups[(g.district, g.block, g.category, g.root_cause)].append(g)

    week_index = {w: i for i, w in enumerate(weeks)}
    clusters = {
        cluster_id(key): _make_cluster(key, items, week_index, as_of)
        for key, items in groups.items()
        if len(items) >= min_size
    }
    volume_reference = max([10, *(c.count for c in clusters.values())])
    for cluster in clusters.values():
        _score(cluster, volume_reference)
    return clusters


# --------------------------------------------------------------------------- #
# Alerts
# --------------------------------------------------------------------------- #
def detect_spikes(
    series: Sequence[int],
    baseline_weeks: int = 8,
    min_history: int = 4,
    z_threshold: float = 3.0,
    min_count: int = 4,
) -> list[dict[str, float]]:
    """Weeks whose count is anomalously high against the trailing baseline.

    The standard deviation is floored at 1.0 so that a quiet series (all
    zeros) does not alert on a single complaint.
    """
    flagged = []
    for i in range(min_history, len(series)):
        history = series[max(0, i - baseline_weeks) : i]
        mean = statistics.fmean(history)
        std = max(1.0, statistics.pstdev(history))
        z = (series[i] - mean) / std
        if series[i] >= min_count and z >= z_threshold:
            flagged.append({"week": i, "count": series[i], "baseline_mean": round(mean, 2),
                            "baseline_std": round(std, 2), "z_score": round(z, 2)})
    return flagged


def build_alerts(
    records: Sequence[Grievance], weeks: list[date], as_of: date
) -> list[dict[str, object]]:
    """Active emerging-issue alerts (flagged in either of the last two weeks)."""
    week_index = {w: i for i, w in enumerate(weeks)}
    series: dict[ClusterKey, list[int]] = defaultdict(lambda: [0] * len(weeks))
    first_in_week: dict[tuple[ClusterKey, int], date] = {}
    for g in records:
        key = (g.district, g.block, g.category, g.root_cause)
        wi = week_index[week_start(g.created_at)]
        series[key][wi] += 1
        slot = (key, wi)
        if slot not in first_in_week or g.created_at < first_in_week[slot]:
            first_in_week[slot] = g.created_at

    last = len(weeks) - 1
    alerts: list[dict[str, object]] = []
    for key, counts in series.items():
        flags = {f["week"]: f for f in detect_spikes(counts)}
        latest = next((w for w in (last, last - 1) if w in flags), None)
        if latest is None:
            continue
        start = latest
        while start - 1 in flags:
            start -= 1
        first_flag = flags[start]
        detected_on = min(weeks[start] + timedelta(days=6), as_of)
        first_complaint = first_in_week[(key, start)]
        category = CATEGORY_BY_CODE[key[2]]
        rc = root_cause(key[2], key[3])
        alerts.append({
            "cluster_id": cluster_id(key),
            "district": key[0],
            "block": key[1],
            "category": key[2],
            "category_label_en": category.label_en,
            "category_label_hi": category.label_hi,
            "department": category.department,
            "root_cause": key[3],
            "root_cause_label_en": rc.label_en,
            "root_cause_label_hi": rc.label_hi,
            "week_start": weeks[latest].isoformat(),
            "count": flags[latest]["count"],
            "baseline_mean": first_flag["baseline_mean"],
            "z_score": flags[latest]["z_score"],
            "episode_start": weeks[start].isoformat(),
            "detected_on": detected_on.isoformat(),
            "days_to_detect": (detected_on - first_complaint).days,
            "explanation_en": (
                f"{flags[latest]['count']} complaints in the week of {weeks[latest].isoformat()} "
                f"vs a usual {first_flag['baseline_mean']} per week (z = {flags[latest]['z_score']})."
            ),
            "explanation_hi": (
                f"{weeks[latest].isoformat()} वाले सप्ताह में {flags[latest]['count']} शिकायतें, "
                f"जबकि सामान्य औसत {first_flag['baseline_mean']} प्रति सप्ताह है (z = {flags[latest]['z_score']})।"
            ),
        })
    alerts.sort(key=lambda a: -float(str(a["z_score"])))
    return alerts


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def analyze(
    records: Sequence[Grievance],
    *,
    window_days: int,
    threshold: float,
    min_cluster_size: int,
) -> Analysis:
    """Run the full analytics pipeline over the current record set."""
    if not records:
        today = date.today()
        return Analysis(today, [week_start(today)], {}, [], {})
    mark_repeats(records, window_days, threshold)
    as_of = max(g.created_at for g in records)
    first = week_start(min(g.created_at for g in records))
    weeks = [first + timedelta(weeks=i) for i in range((week_start(as_of) - first).days // 7 + 1)]
    return Analysis(
        as_of=as_of,
        weeks=weeks,
        clusters=build_clusters(records, weeks, as_of, min_cluster_size),
        alerts=build_alerts(records, weeks, as_of),
        by_id={g.id: g for g in records},
    )
