"""Before/after impact of a preventive intervention on its root-cause cluster."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from .records import Grievance

WINDOW_DAYS = 28  # 4 weeks either side of the intervention start


def _per_week(items: list[Grievance], days: int) -> float | None:
    return round(len(items) / (days / 7), 2) if days else None


def _repeat_share(items: list[Grievance]) -> float | None:
    return round(sum(g.is_repeat for g in items) / len(items), 3) if items else None


def intervention_impact(
    records: Iterable[Grievance], intervention: dict[str, Any], as_of: date
) -> dict[str, Any]:
    """Weekly complaint volume and repeat rate, 4 weeks before vs after the start date.

    Only grievances in the intervention's cluster (district, block, category,
    root cause) are counted. The "after" window is truncated at ``as_of``.
    """
    key = (
        intervention["district"],
        intervention["block"],
        intervention["category"],
        intervention["root_cause"],
    )
    start = date.fromisoformat(intervention["start_date"])
    cluster = [g for g in records if (g.district, g.block, g.category, g.root_cause) == key]
    after_days = max(0, min(WINDOW_DAYS, (as_of - start).days + 1))
    before = [g for g in cluster if start - timedelta(days=WINDOW_DAYS) <= g.created_at < start]
    after = [g for g in cluster if start <= g.created_at < start + timedelta(days=after_days)]
    return {
        "before_per_week": _per_week(before, WINDOW_DAYS),
        "after_per_week": _per_week(after, after_days),
        "before_repeat_rate": _repeat_share(before),
        "after_repeat_rate": _repeat_share(after),
        "after_window_days": after_days,
    }
