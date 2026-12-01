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

import random
from dataclasses import dataclass
from datetime import date, timedelta

from .geo import DISTRICTS
from .taxonomy import CATEGORY_BY_CODE

AS_OF = date(2026, 11, 29)
WEEKS = 16

PLACES_EN = ("Rampur", "Khajuri", "Pipliya", "Barkheda", "Nayagaon", "Kolar", "Sukhi Sewania", "Ward 12")
PLACES_HI = ("रामपुर", "खजूरी", "पिपलिया", "बरखेड़ा", "नयागांव", "कोलार", "वार्ड 12")

TEMPLATES: dict[tuple[str, str], tuple[str, ...]] = {
    ("water_supply", "handpump_failure"): (
        "The handpump in {p} is broken again, no drinking water for {n} days.",
        "Handpump near school in {p} not working, villagers fetching water from far.",
        "{p} गांव का हैंडपंप फिर से खराब है, {n} दिन से पानी नहीं मिल रहा।",
        "हमारे मोहल्ले {p} का हैंडपंप बंद पड़ा है, पीने का पानी नहीं है।",
    ),
    ("water_supply", "pipeline_leak"): (
        "Water pipeline leakage on main road in {p}, water wasted and supply low.",
        "Broken pipe leak near {p} tank, tap water not reaching houses.",
        "{p} में पाइपलाइन में लीकेज है, नल में पानी नहीं आ रहा।",
        "मुख्य सड़क पर पाइप फूट गया है {p}, पानी बह रहा है और सप्लाई कम है।",
    ),
    ("water_supply", "water_quality"): (
        "Dirty muddy water coming in tap at {p}, children falling sick.",
        "{p} में नल से गंदा और मटमैला पानी आ रहा है।",
    ),
    ("water_supply", "irregular_supply"): (
        "Water supply irregular in {p}, tap water not coming for {n} days.",
        "{p} में पानी की सप्लाई अनियमित है, नल में पानी नहीं आ रहा।",
    ),
    ("electricity", "transformer_failure"): (
        "Transformer burnt in {p} again, no electricity for {n} days.",
        "The transformer at {p} fails every week due to overload, power gone.",
        "{p} का ट्रांसफार्मर फिर जल गया है, {n} दिन से बिजली नहीं है।",
        "ट्रांसफार्मर बार-बार खराब हो रहा है {p} में, बिजली नहीं है।",
    ),
    ("electricity", "billing_error"): (
        "Excess bill received, meter wrong reading at {p}.",
        "{p} में बिजली का ज्यादा बिल आया है, मीटर की गलत रीडिंग।",
    ),
    ("electricity", "outage"): (
        "Power cut every evening in {p}, low voltage problem.",
        "{p} में रोज़ बिजली कटौती हो रही है, कम वोल्टेज की समस्या।",
    ),
    ("pension", "payment_delay"): (
        "Old age pension not received for {n} months in {p}.",
        "My widow pension has stopped, not received since {n} months.",
        "वृद्धावस्था पेंशन {n} महीने से नहीं मिली है, {p}।",
        "विधवा पेंशन रुकी हुई है, {n} महीने से पेंशन नहीं आई।",
    ),
    ("pension", "ekyc_linkage"): (
        "Pension stuck due to KYC, bank account seeding pending.",
        "पेंशन के लिए केवाईसी और आधार लिंक नहीं हो पा रहा, खाता सीडिंग बाकी।",
    ),
    ("pension", "eligibility_rejection"): (
        "My pension application rejected and name removed from list.",
        "पेंशन सूची से नाम कट गया है, अपात्र बताया गया।",
    ),
    ("ration_pds", "shop_closed"): (
        "Fair price shop in {p} remains closed, ration not distributed.",
        "{p} की राशन दुकान बंद रहती है, नहीं खुलती।",
    ),
    ("ration_pds", "short_supply"): (
        "Ration dealer giving less ration and short wheat at {p}.",
        "{p} में कम तौल कर राशन दिया जा रहा है, गेहूं कम दिया।",
    ),
    ("ration_pds", "biometric_failure"): (
        "Ration not given because biometric thumb not matching on ePOS machine.",
        "अंगूठा मशीन में नहीं लग रहा, बायोमेट्रिक के कारण राशन नहीं मिला।",
    ),
    ("roads", "potholes"): (
        "Big potholes on the road from {p} to tehsil, accidents happening.",
        "{p} की सड़क पर बड़े गड्ढे हैं, दुर्घटना हो रही है।",
    ),
    ("roads", "waterlogging"): (
        "Waterlogging on road at {p} after rain.",
        "{p} की सड़क पर बारिश के बाद जलभराव है।",
    ),
    ("roads", "incomplete_work"): (
        "Road construction stopped and left incomplete at {p}.",
        "{p} में सड़क का अधूरा निर्माण पड़ा है, निर्माण रुका है।",
    ),
    ("sanitation", "garbage_collection"): (
        "Garbage not collected in {p} for {n} days.",
        "{p} में {n} दिन से कचरा गाड़ी नहीं आई, कूड़ा पड़ा है।",
    ),
    ("sanitation", "drain_blockage"): (
        "Drain blocked and overflowing in {p}, sewer water on street.",
        "Same drain in {p} blocked again after cleaning, overflow continues.",
        "{p} में नाली चोक है, सीवर का पानी सड़क पर बह रहा है।",
        "{p} की नाली सफाई के बाद फिर से चोक हो गई है।",
    ),
    ("land_revenue", "mutation_delay"): (
        "Mutation application pending for {n} months, patwari not processing.",
        "नामांतरण का आवेदन {n} महीने से लंबित है, पटवारी काम नहीं कर रहा।",
    ),
    ("land_revenue", "demarcation"): (
        "Land demarcation pending, boundary dispute with neighbour.",
        "भूमि का सीमांकन लंबित है, मेड़ विवाद है।",
    ),
    ("land_revenue", "record_error"): (
        "Wrong entry in khasra record error in land name.",
        "खसरे में गलत नाम दर्ज है, भूमि रिकॉर्ड में त्रुटि।",
    ),
    ("health", "staff_absence"): (
        "No doctor at the health centre in {p}, doctor absent for days.",
        "{p} के स्वास्थ्य केंद्र में डॉक्टर नहीं आते, अनुपस्थित रहते हैं।",
    ),
    ("health", "medicine_stockout"): (
        "Medicine not available at hospital in {p}, out of stock.",
        "{p} अस्पताल में दवा नहीं है।",
    ),
    ("health", "ambulance_delay"): (
        "Ambulance 108 came after 2 hours in {p}.",
        "{p} में एम्बुलेंस बहुत देर से आई।",
    ),
}

# Ambiguous / vague texts: realistic noise so classification is not trivial.
NOISY: tuple[tuple[str, str], ...] = (
    ("water_supply", "No electricity so the water pump is not running, no water in {p}."),
    ("electricity", "Power problem in {p}, please help."),
    ("sanitation", "Very dirty area near {p} market, nobody comes."),
    ("roads", "Water on road in {p}, cannot walk."),
    ("health", "Please help, problem at government centre in {p}."),
    ("pension", "Payment not received for scheme in {p}."),
)

PII_SUFFIXES = (
    " Contact 98{d}.",
    " मेरा नाम रमेश कुमार है।",
    " My name is Sunita Verma, call +91 97{d}.",
    " Email me at citizen{n}@example.com",
)

@dataclass(frozen=True)
class PlantedPattern:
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
    PlantedPattern("Sehore", "Ashta", "water_supply", "handpump_failure", (5, 7), 22, 0.35, (1, 3), (1, 6)),
    PlantedPattern("Vidisha", "Ganjbasoda", "water_supply", "pipeline_leak", (0, 1), 60, 0.10, (2, 4), (2, 5),
                   spike=(9, 12)),
    PlantedPattern("Bhopal", "Huzur", "sanitation", "drain_blockage", (3, 5), 18, 0.15, (1, 2), (1, 1)),
    PlantedPattern("Raisen", "Begumganj", "pension", "payment_delay", (3, 4), 40, 0.20, (1, 3), (20, 45)),
    PlantedPattern("Indore", "Mhow", "electricity", "transformer_failure", (2, 4), 25, 0.25, (2, 3), (1, 4)),
)


@dataclass(frozen=True)
class RawGrievance:
    """Source-system shape before redaction/enrichment."""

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


def generate(seed: int = 42) -> list[RawGrievance]:
    """Build the synthetic dataset (deterministic for a given seed)."""
    rng = random.Random(seed)  # nosec B311 (synthetic demo data only)
    start = AS_OF - timedelta(weeks=WEEKS) + timedelta(days=1)
    out: list[RawGrievance] = []
    background_keys = list(TEMPLATES)

    def day_in_week(week: int) -> date:
        return min(AS_OF, start + timedelta(days=week * 7 + rng.randint(0, 6)))

    # Background noise across every block.
    for district, blocks in DISTRICTS.items():
        for block in blocks:
            recent_citizens: list[str] = []
            for week in range(WEEKS):
                for _ in range(rng.randint(1, 4)):
                    if rng.random() < 0.06:
                        cat, template = rng.choice(NOISY)
                    else:
                        cat, rc = rng.choice(background_keys)
                        template = rng.choice(TEMPLATES[(cat, rc)])
                    created = day_in_week(week)
                    if recent_citizens and rng.random() < 0.05:
                        citizen = rng.choice(recent_citizens[-20:])
                    else:
                        citizen = f"bg-{district}-{block}-{len(out)}"
                        recent_citizens.append(citizen)
                    sla = CATEGORY_BY_CODE[cat].sla_days
                    closed, status, reopened, sat = _outcome(
                        rng, created, (1, max(2, int(sla * 1.3))), 0.07, (2, 5))
                    out.append(RawGrievance(_with_pii(rng, _fill(rng, template)), district, block,
                                            created, closed, status, reopened, citizen, sat, cat))

    # Planted service-delivery patterns.
    for pattern in PLANTED:
        pool = [f"p-{pattern.block}-{i}" for i in range(pattern.pool)]
        templates = TEMPLATES[(pattern.category, pattern.root_cause)]
        for week in range(WEEKS):
            low, high = pattern.spike if pattern.spike and week >= WEEKS - 2 else pattern.weekly
            for _ in range(rng.randint(low, high)):
                created = day_in_week(week)
                closed, status, reopened, sat = _outcome(
                    rng, created, pattern.resolution_days, pattern.reopen_p, pattern.satisfaction)
                text = _with_pii(rng, _fill(rng, rng.choice(templates)))
                out.append(RawGrievance(text, pattern.district, pattern.block, created, closed, status,
                                        reopened, rng.choice(pool), sat, pattern.category))

    out.sort(key=lambda r: (r.created_at, r.district, r.block, r.text))
    return out
