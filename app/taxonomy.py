"""Bilingual service taxonomy: category -> department, service standard and
root-cause hypotheses with preventive (not reactive) interventions.

Owners are *roles*, never named individuals: the system recommends
service-level fixes and never targets a person.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RootCause:
    """A hypothesised service-delivery cause and its preventive intervention (bilingual)."""

    code: str
    label_en: str
    label_hi: str
    terms: tuple[str, ...]
    intervention_en: str
    intervention_hi: str


@dataclass(frozen=True)
class Category:  # pylint: disable=too-many-instance-attributes  # mirrors taxonomy.json
    """A service category: department, owner role, service standard and root causes."""

    code: str
    label_en: str
    label_hi: str
    department: str
    owner_role: str
    sla_days: int
    terms: tuple[str, ...]
    root_causes: tuple[RootCause, ...]


DATA_FILE = Path(__file__).with_name("data") / "taxonomy.json"


def _root_cause(raw: dict[str, Any]) -> RootCause:
    return RootCause(
        code=raw["code"],
        label_en=raw["label_en"],
        label_hi=raw["label_hi"],
        terms=tuple(raw["terms"]),
        intervention_en=raw["intervention_en"],
        intervention_hi=raw["intervention_hi"],
    )


def _category(raw: dict[str, Any]) -> Category:
    return Category(
        code=raw["code"],
        label_en=raw["label_en"],
        label_hi=raw["label_hi"],
        department=raw["department"],
        owner_role=raw["owner_role"],
        sla_days=int(raw["sla_days"]),
        terms=tuple(raw["terms"]),
        root_causes=tuple(_root_cause(rc) for rc in raw["root_causes"]),
    )


def load_taxonomy(path: Path = DATA_FILE) -> tuple[tuple[Category, ...], Category, RootCause]:
    """Load and validate the taxonomy data file (categories, fallback, unclassified)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    categories = tuple(_category(c) for c in raw["categories"])
    codes = [c.code for c in categories]
    if len(codes) != len(set(codes)):
        raise ValueError("duplicate category codes in taxonomy")
    for category in categories:
        if category.sla_days <= 0 or not category.root_causes:
            raise ValueError(f"category {category.code} needs a positive SLA and root causes")
    return categories, _category(raw["other"]), _root_cause(raw["unclassified"])


CATEGORIES, OTHER, UNCLASSIFIED = load_taxonomy()

CATEGORY_BY_CODE: dict[str, Category] = {c.code: c for c in (*CATEGORIES, OTHER)}


def root_cause(category_code: str, code: str) -> RootCause:
    """Look up a root cause within a category (falls back to UNCLASSIFIED)."""
    category = CATEGORY_BY_CODE.get(category_code, OTHER)
    for rc in category.root_causes:
        if rc.code == code:
            return rc
    return UNCLASSIFIED


@cache
def term_matcher(term: str) -> re.Pattern[str]:
    """Compile a matcher for one taxonomy term.

    Latin-script terms use word boundaries (so "bill" does not match
    "billion") but accept a plural suffix ("pothole" -> "potholes");
    Devanagari terms use substring matching because Hindi inflects by
    suffix (e.g. "गड्ढा" / "गड्ढे").
    """
    term = term.lower()
    if term.isascii():
        return re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?:s|es)?(?![a-z0-9])")
    return re.compile(re.escape(term))


@cache
def any_term_matcher(terms: tuple[str, ...]) -> re.Pattern[str] | None:
    """One combined pattern per term list: a fast gate before per-term checks."""
    if not terms:
        return None
    return re.compile("|".join(term_matcher(t).pattern for t in terms))


def matched_terms(normalized_text: str, terms: tuple[str, ...]) -> list[str]:
    """Return taxonomy terms present in already-normalised text.

    Most term lists do not match a given complaint, so a single combined
    search rejects them before the per-term loop (identical results).
    """
    gate = any_term_matcher(terms)
    if gate is None or not gate.search(normalized_text):
        return []
    return [t for t in terms if term_matcher(t).search(normalized_text)]


def as_dict(category: Category) -> dict[str, object]:
    """JSON-friendly view of a category for the UI."""
    return {
        "code": category.code,
        "label_en": category.label_en,
        "label_hi": category.label_hi,
        "department": category.department,
        "owner_role": category.owner_role,
        "sla_days": category.sla_days,
        "root_causes": [
            {"code": rc.code, "label_en": rc.label_en, "label_hi": rc.label_hi}
            for rc in (*category.root_causes, UNCLASSIFIED)
        ],
    }
