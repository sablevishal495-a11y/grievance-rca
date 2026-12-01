"""Deterministic synthetic, de-identified grievance dataset for the demo/pilot.

No real complaint data is used. Five service-delivery patterns are planted so
the dashboard has a realistic story to surface:

1. Sehore / Ashta      - chronic hand-pump breakdowns, many repeat callers.
2. Vidisha / Ganjbasoda - pipeline leakage spiking in the last two weeks.
3. Bhopal / Huzur      - drains "closed" fast but re-blocked (closure without fix).
4. Raisen / Begumganj  - pension payment delays breaching the service standard.
5. Indore / Mhow       - repeated transformer failures.

Some texts deliberately contain fake phone numbers / names so the redaction
step is exercised on ingest.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .geo import DISTRICTS
from .records import RawGrievance
from .taxonomy import CATEGORY_BY_CODE

AS_OF = date(2026, 11, 29)
WEEKS = 16

_TEMPLATE_DATA = json.loads(
    (Path(__file__).with_name("data") / "sample_templates.json").read_text(encoding="utf-8")
)

PLACES_EN: tuple[str, ...] = tuple(_TEMPLATE_DATA["places_en"])
PLACES_HI: tuple[str, ...] = tuple(_TEMPLATE_DATA["places_hi"])
TEMPLATES: dict[tuple[str, str], tuple[str, ...]] = {
    (t["category"], t["root_cause"]): tuple(t["texts"]) for t in _TEMPLATE_DATA["templates"]
}
# Ambiguous / vague texts: realistic noise so classification is not trivial.
NOISY: tuple[tuple[str, str], ...] = tuple(
    (n["category"], n["text"]) for n in _TEMPLATE_DATA["noisy"]
)
PII_SUFFIXES: tuple[str, ...] = tuple(_TEMPLATE_DATA["pii_suffixes"])


@dataclass(frozen=True)
class PlantedPattern:  # pylint: disable=too-many-instance-attributes  # scenario spec
    """A recurring service-delivery failure injected into the synthetic data."""

    district: str
    block: str
    category: str
    root_cause: str
    weekly: tuple[int, int]
    pool: int  # number of distinct complainants (small pool => repeat callers)
    reopen_p: float
    satisfaction: tuple[int, int]
    resolution_days: tuple[int, int]
    spike: tuple[int, int] | None = None  # weekly volume in the last two weeks


PLANTED: tuple[PlantedPattern, ...] = (
    PlantedPattern(
        "Sehore", "Ashta", "water_supply", "handpump_failure", (5, 7), 22, 0.35, (1, 3), (1, 6)
    ),
    PlantedPattern(
        "Vidisha",
        "Ganjbasoda",
        "water_supply",
        "pipeline_leak",
        (0, 1),
        60,
        0.10,
        (2, 4),
        (2, 5),
        spike=(9, 12),
    ),
    PlantedPattern(
        "Bhopal", "Huzur", "sanitation", "drain_blockage", (3, 5), 18, 0.15, (1, 2), (1, 1)
    ),
    PlantedPattern(
        "Raisen", "Begumganj", "pension", "payment_delay", (3, 4), 40, 0.20, (1, 3), (20, 45)
    ),
    PlantedPattern(
        "Indore", "Mhow", "electricity", "transformer_failure", (2, 4), 25, 0.25, (2, 3), (1, 4)
    ),
)


def _fill(rng: random.Random, template: str) -> str:
    place = rng.choice(PLACES_HI if any("ऀ" <= ch <= "ॿ" for ch in template) else PLACES_EN)
    return template.format(p=place, n=rng.randint(2, 15))


def _with_pii(rng: random.Random, text: str) -> str:
    if rng.random() < 0.08:
        suffix = rng.choice(PII_SUFFIXES)
        text += suffix.format(d=rng.randint(10_000_000, 99_999_999), n=rng.randint(1, 99))
    return text


def _outcome(
    rng: random.Random, created: date, days: tuple[int, int], reopen_p: float, sat: tuple[int, int]
) -> tuple[date | None, str, bool, int | None]:
    closed = created + timedelta(days=rng.randint(*days))
    if closed > AS_OF:
        return None, "open", False, None
    satisfaction = rng.randint(*sat) if rng.random() < 0.7 else None
    return closed, "closed", rng.random() < reopen_p, satisfaction


class _DatasetBuilder:
    """Generates the synthetic dataset; one shared RNG keeps the output deterministic."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)  # nosec B311 (synthetic demo data only)
        self.start = AS_OF - timedelta(weeks=WEEKS) + timedelta(days=1)
        self.out: list[RawGrievance] = []

    def day_in_week(self, week: int) -> date:
        """A random day within week ``week`` of the window (never after AS_OF)."""
        return min(AS_OF, self.start + timedelta(days=week * 7 + self.rng.randint(0, 6)))

    def _pick_template(self) -> tuple[str, str]:
        """(category, template), with ~6% deliberately vague texts."""
        if self.rng.random() < 0.06:
            return self.rng.choice(NOISY)
        category, root = self.rng.choice(list(TEMPLATES))
        return category, self.rng.choice(TEMPLATES[(category, root)])

    def _citizen(self, district: str, block: str, recent: list[str]) -> str:
        """Mostly new complainants; ~5% are recent callers coming back."""
        if recent and self.rng.random() < 0.05:
            return self.rng.choice(recent[-20:])
        citizen = f"bg-{district}-{block}-{len(self.out)}"
        recent.append(citizen)
        return citizen

    def background(self, district: str, block: str) -> None:
        """1-4 ordinary complaints per week across random categories."""
        recent: list[str] = []
        for week in range(WEEKS):
            for _ in range(self.rng.randint(1, 4)):
                category, template = self._pick_template()
                created = self.day_in_week(week)
                citizen = self._citizen(district, block, recent)
                sla = CATEGORY_BY_CODE[category].sla_days
                closed, status, reopened, sat = _outcome(
                    self.rng, created, (1, max(2, int(sla * 1.3))), 0.07, (2, 5)
                )
                text = _with_pii(self.rng, _fill(self.rng, template))
                self.out.append(
                    RawGrievance(
                        text,
                        district,
                        block,
                        created,
                        closed,
                        status,
                        reopened,
                        citizen,
                        sat,
                        category,
                    )
                )

    def planted(self, pattern: PlantedPattern) -> None:
        """A recurring failure: small complainant pool, optional late spike."""
        pool = [f"p-{pattern.block}-{i}" for i in range(pattern.pool)]
        templates = TEMPLATES[(pattern.category, pattern.root_cause)]
        for week in range(WEEKS):
            low, high = pattern.spike if pattern.spike and week >= WEEKS - 2 else pattern.weekly
            for _ in range(self.rng.randint(low, high)):
                created = self.day_in_week(week)
                closed, status, reopened, sat = _outcome(
                    self.rng,
                    created,
                    pattern.resolution_days,
                    pattern.reopen_p,
                    pattern.satisfaction,
                )
                text = _with_pii(self.rng, _fill(self.rng, self.rng.choice(templates)))
                self.out.append(
                    RawGrievance(
                        text,
                        pattern.district,
                        pattern.block,
                        created,
                        closed,
                        status,
                        reopened,
                        self.rng.choice(pool),
                        sat,
                        pattern.category,
                    )
                )


def generate(seed: int = 42) -> list[RawGrievance]:
    """Build the synthetic dataset (deterministic for a given seed)."""
    builder = _DatasetBuilder(seed)
    for district, blocks in DISTRICTS.items():
        for block in blocks:
            builder.background(district, block)
    for pattern in PLANTED:
        builder.planted(pattern)
    return sorted(builder.out, key=lambda r: (r.created_at, r.district, r.block, r.text))
