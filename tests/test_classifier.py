"""Bilingual taxonomy classification, evaluation metrics and taxonomy loading."""

import json

import pytest

from app.classifier import classify, evaluate
from app.sample_data import generate
from app.taxonomy import CATEGORIES, DATA_FILE, load_taxonomy, matched_terms, term_matcher
from app.textproc import normalize


@pytest.mark.parametrize(
    ("text", "category", "root"),
    [
        ("The handpump in Rampur is broken, no drinking water", "water_supply", "handpump_failure"),
        ("गांव का हैंडपंप खराब है, पानी नहीं मिल रहा", "water_supply", "handpump_failure"),
        ("Transformer burnt again, no electricity", "electricity", "transformer_failure"),
        ("वृद्धावस्था पेंशन 3 महीने से नहीं मिली", "pension", "payment_delay"),
        ("नाली चोक है, सीवर का पानी सड़क पर", "sanitation", "drain_blockage"),
        ("Big potholes on the road", "roads", "potholes"),
        ("नामांतरण का आवेदन लंबित है", "land_revenue", "mutation_delay"),
        ("अंगूठा मशीन में नहीं लग रहा, राशन नहीं मिला", "ration_pds", "biometric_failure"),
    ],
)
def test_classifies_bilingual_complaints(text, category, root):
    """Classifies bilingual complaints."""
    result = classify(text)
    assert (result.category, result.root_cause) == (category, root)
    assert result.category_terms or result.root_cause_terms  # explainable
    assert 0 < result.confidence <= 1


def test_unknown_text_routes_to_other():
    """Unknown text routes to other."""
    result = classify("hello, I have a question about something")
    assert (
        result.category == "other"
        and result.root_cause == "unclassified"
        and result.confidence == 0
    )


def test_latin_terms_respect_word_boundaries():
    """Latin terms respect word boundaries."""
    assert matched_terms("billion dollars", ("bill",)) == []
    assert matched_terms("electricity bill high", ("bill",)) == ["bill"]


def test_every_category_has_roles_not_people():
    """Every category has roles not people."""
    for category in CATEGORIES:
        assert category.owner_role and category.sla_days > 0
        assert category.root_causes, category.code


def test_evaluate_computes_macro_f1():
    """Evaluate computes macro f1."""
    report = evaluate([("a", "a"), ("a", "b"), ("b", "b"), ("b", "b")])
    per = {c["category"]: c for c in report["per_class"]}
    assert per["a"]["precision"] == 1.0 and per["a"]["recall"] == 0.5
    assert per["b"]["precision"] == pytest.approx(0.667, abs=1e-3)
    assert report["accuracy"] == 0.75
    assert report["macro_f1"] == pytest.approx((0.667 + 0.8) / 2, abs=1e-3)


def test_evaluate_empty():
    """Evaluate empty."""
    assert evaluate([])["macro_f1"] == 0.0


def test_gate_matches_per_term_results():
    """The combined-regex fast path must return exactly the per-term matches."""
    for raw in generate()[:300]:
        text = normalize(raw.text)
        for category in CATEGORIES:
            for terms in (category.terms, *(rc.terms for rc in category.root_causes)):
                assert matched_terms(text, terms) == [
                    t for t in terms if term_matcher(t).search(text)
                ]


def test_taxonomy_file_is_validated(tmp_path):
    """Taxonomy file is validated."""

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    categories, other, unclassified = load_taxonomy()
    assert len(categories) == 8 and other.code == "other" and unclassified.code == "unclassified"

    duplicate = {**data, "categories": [*data["categories"], data["categories"][0]]}
    bad_sla = {**data, "categories": [{**data["categories"][0], "sla_days": 0}]}
    for broken in (duplicate, bad_sla):
        path = tmp_path / "taxonomy.json"
        path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError):
            load_taxonomy(path)
