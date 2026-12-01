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
class Cluster:  # pylint: disable=too-many-instance-attributes  # flat API record
    """A root-cause cluster: one (district, block, category, root cause), its signals and score."""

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
        """The (district, block, category, root cause) tuple identifying this cluster."""
        return (self.district, self.block, self.category, self.root_cause)

    @property
    def department(self) -> str:
        """Department responsible for the cluster's category."""
        return CATEGORY_BY_CODE[self.category].department

    def to_dict(self) -> dict[str, object]:
        """JSON-ready view with bilingual labels, rates, drivers and the recommended action."""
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
    """Result of one analytics run over the full record set."""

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
        Driver(
            factor=name,
            value=rates[name],
            weight=weight,
            contribution=round(100 * weight * rates[name], 1),
        )
        for name, weight in SCORE_WEIGHTS.items()
    ]
    drivers.sort(key=lambda d: -d["contribution"])
    cluster.rates = rates
    cluster.drivers = drivers
    cluster.score = round(sum(d["contribution"] for d in drivers), 1)


def _weekly_counts(items: list[Grievance], week_index: dict[date, int]) -> list[int]:
    weekly = [0] * len(week_index)
    for g in items:
        weekly[week_index[week_start(g.created_at)]] += 1
    return weekly


class SignalCounts(TypedDict):
    """Counts behind every resolution-quality signal of a cluster."""

    count: int
    unique_complainants: int
    repeat_count: int
    reopen_count: int
    closed_count: int
    open_count: int
    sla_breaches: int
    rated: int
    low_satisfaction: int
    repeated_after_closure: int


def _satisfaction_counts(items: list[Grievance]) -> tuple[int, int]:
    """(number of rated closures, number rated 1-2 out of 5)."""
    ratings = [g.satisfaction for g in items if g.satisfaction is not None]
    return len(ratings), sum(rating <= 2 for rating in ratings)


def _signal_counts(items: list[Grievance], as_of: date) -> SignalCounts:
    closed = sum(g.closed_at is not None for g in items)
    rated, low = _satisfaction_counts(items)
    return SignalCounts(
        count=len(items),
        unique_complainants=len({g.citizen_hash or g.id for g in items}),
        repeat_count=sum(g.is_repeat for g in items),
        reopen_count=sum(g.reopened for g in items),
        closed_count=closed,
        open_count=len(items) - closed,
        sla_breaches=sum(g.breached_sla(as_of) for g in items),
        rated=rated,
        low_satisfaction=low,
        repeated_after_closure=sum(g.repeated_after_closure for g in items),
    )


def _median_resolution(items: list[Grievance]) -> float | None:
    days = [d for g in items if (d := g.resolution_days) is not None]
    return statistics.median(days) if days else None


def _make_cluster(
    key: ClusterKey, items: list[Grievance], week_index: dict[date, int], as_of: date
) -> Cluster:
    """Aggregate one group of grievances into a cluster (signals only, no score)."""
    newest_first = sorted(items, key=lambda r: r.created_at, reverse=True)
    return Cluster(
        id=cluster_id(key),
        district=key[0],
        block=key[1],
        category=key[2],
        root_cause=key[3],
        grievance_ids=[g.id for g in newest_first],
        weekly=_weekly_counts(items, week_index),
        median_resolution_days=_median_resolution(items),
        first_seen=newest_first[-1].created_at,
        last_seen=newest_first[0].created_at,
        **_signal_counts(items, as_of),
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
            flagged.append(
                {
                    "week": i,
                    "count": series[i],
                    "baseline_mean": round(mean, 2),
                    "baseline_std": round(std, 2),
                    "z_score": round(z, 2),
                }
            )
    return flagged


Spike = dict[str, float]


def _cluster_week_series(
    records: Sequence[Grievance], weeks: list[date]
) -> tuple[dict[ClusterKey, list[int]], dict[tuple[ClusterKey, int], date]]:
    """Weekly counts per cluster key, plus the first complaint date in each week."""
    week_index = {w: i for i, w in enumerate(weeks)}
    series: dict[ClusterKey, list[int]] = defaultdict(lambda: [0] * len(weeks))
    first_in_week: dict[tuple[ClusterKey, int], date] = {}
    for g in records:
        key = (g.district, g.block, g.category, g.root_cause)
        slot = (key, week_index[week_start(g.created_at)])
        series[key][slot[1]] += 1
        first_in_week[slot] = min(first_in_week.get(slot, g.created_at), g.created_at)
    return series, first_in_week


def _active_episode(flags: dict[int, Spike], last_week: int) -> tuple[int, int] | None:
    """(first, latest) flagged week of a spike still active in the last two weeks."""
    latest = next((w for w in (last_week, last_week - 1) if w in flags), None)
    if latest is None:
        return None
    start = latest
    while start - 1 in flags:
        start -= 1
    return start, latest


@dataclass(frozen=True)
class Episode:
    """A spike still active in the last two weeks, for one cluster key."""

    key: ClusterKey
    latest: Spike  # most recent flagged week
    first: Spike  # first flagged week of the episode
    week: date  # start of the most recent flagged week
    episode_start: date
    detected_on: date
    first_complaint: date


def _alert(ep: Episode) -> dict[str, object]:
    """Bilingual, explainable alert payload for one episode."""
    key = ep.key
    category = CATEGORY_BY_CODE[key[2]]
    rc = root_cause(key[2], key[3])
    count, baseline, z = ep.latest["count"], ep.first["baseline_mean"], ep.latest["z_score"]
    week = ep.week
    return {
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
        "week_start": week.isoformat(),
        "count": count,
        "baseline_mean": baseline,
        "z_score": z,
        "episode_start": ep.episode_start.isoformat(),
        "detected_on": ep.detected_on.isoformat(),
        "days_to_detect": (ep.detected_on - ep.first_complaint).days,
        "explanation_en": f"{count} complaints in the week of {week.isoformat()} "
        f"vs a usual {baseline} per week (z = {z}).",
        "explanation_hi": f"{week.isoformat()} वाले सप्ताह में {count} शिकायतें, "
        f"जबकि सामान्य औसत {baseline} प्रति सप्ताह है (z = {z})।",
    }


def build_alerts(
    records: Sequence[Grievance], weeks: list[date], as_of: date
) -> list[dict[str, object]]:
    """Active emerging-issue alerts (flagged in either of the last two weeks)."""
    series, first_in_week = _cluster_week_series(records, weeks)
    alerts: list[dict[str, object]] = []
    for key, counts in series.items():
        flags = {int(f["week"]): f for f in detect_spikes(counts)}
        episode = _active_episode(flags, len(weeks) - 1)
        if episode is None:
            continue
        start, latest = episode
        alerts.append(
            _alert(
                Episode(
                    key=key,
                    latest=flags[latest],
                    first=flags[start],
                    week=weeks[latest],
                    episode_start=weeks[start],
                    detected_on=min(weeks[start] + timedelta(days=6), as_of),
                    first_complaint=first_in_week[(key, start)],
                )
            )
        )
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
