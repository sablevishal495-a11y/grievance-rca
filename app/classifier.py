"""Explainable taxonomy classifier and evaluation (precision / recall / F1).

The classifier is transparent by design: every prediction carries the exact
terms that produced it, so an officer can see *why* a complaint was routed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .taxonomy import CATEGORIES, CATEGORY_BY_CODE, OTHER, UNCLASSIFIED, matched_terms
from .textproc import normalize


@dataclass(frozen=True)
class Classification:
    category: str
    root_cause: str
    confidence: float
    category_terms: tuple[str, ...]
    root_cause_terms: tuple[str, ...]


def assign_root_cause(normalized_text: str, category_code: str) -> tuple[str, tuple[str, ...]]:
    """Pick the root cause in a category whose terms best match the text."""
    category = CATEGORY_BY_CODE.get(category_code, OTHER)
    best_code: str = UNCLASSIFIED.code
    best_terms: tuple[str, ...] = ()
    for rc in category.root_causes:
        hits = matched_terms(normalized_text, rc.terms)
        if len(hits) > len(best_terms):
            best_code, best_terms = rc.code, tuple(hits)
    return best_code, best_terms


def classify(text: str) -> Classification:
    """Classify a (redacted) complaint into category and root cause."""
    return _classify_normalized(normalize(text))


@lru_cache(maxsize=8192)
def _classify_normalized(norm: str) -> Classification:
    """Pure and deterministic, so repeated/copy-pasted complaints hit the cache."""
    scored: list[tuple[float, str, tuple[str, ...]]] = []
    for category in CATEGORIES:
        cat_hits = matched_terms(norm, category.terms)
        rc_hits = max((len(matched_terms(norm, rc.terms)) for rc in category.root_causes), default=0)
        score = len(cat_hits) + 0.5 * rc_hits
        if score > 0:
            scored.append((score, category.code, tuple(cat_hits)))

    if not scored:
        return Classification(OTHER.code, UNCLASSIFIED.code, 0.0, (), ())

    # Stable ordering: highest score first, then taxonomy order.
    order = {c.code: i for i, c in enumerate(CATEGORIES)}
    scored.sort(key=lambda s: (-s[0], order[s[1]]))
    top_score, top_code, top_terms = scored[0]
    total = sum(s[0] for s in scored)
    rc_code, rc_terms = assign_root_cause(norm, top_code)
    return Classification(top_code, rc_code, round(top_score / total, 3), top_terms, rc_terms)


def evaluate(pairs: Iterable[tuple[str, str]]) -> dict[str, Any]:
    """Per-class and macro-averaged precision/recall/F1 for (truth, predicted)."""
    tp: Counter[str] = Counter()
    fp: Counter[str] = Counter()
    fn: Counter[str] = Counter()
    support: Counter[str] = Counter()
    total = correct = 0
    for truth, pred in pairs:
        total += 1
        support[truth] += 1
        if truth == pred:
            tp[truth] += 1
            correct += 1
        else:
            fp[pred] += 1
            fn[truth] += 1

    per_class: list[dict[str, Any]] = []
    f1_scores: list[float] = []
    for code in sorted(support):
        p_den, r_den = tp[code] + fp[code], tp[code] + fn[code]
        precision = tp[code] / p_den if p_den else 0.0
        recall = tp[code] / r_den if r_den else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1_scores.append(round(f1, 3))
        per_class.append(
            {"category": code, "precision": round(precision, 3), "recall": round(recall, 3),
             "f1": round(f1, 3), "support": support[code]}
        )
    macro_f1 = sum(f1_scores) / len(f1_scores) if f1_scores else 0.0
    return {
        "samples": total,
        "accuracy": round(correct / total, 3) if total else 0.0,
        "macro_f1": round(macro_f1, 3),
        "per_class": per_class,
    }
