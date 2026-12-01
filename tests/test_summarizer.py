import json
from types import SimpleNamespace

from app.config import Settings
from app.summarizer import Summarizer

CLUSTER = {
    "district": "Sehore", "block": "Ashta", "category_label_en": "Drinking water supply",
    "category_label_hi": "पेयजल आपूर्ति", "root_cause_label_en": "Hand-pump breakdown",
    "root_cause_label_hi": "हैंडपंप खराबी", "count": 20, "unique_complainants": 8, "repeat_count": 12,
    "repeated_after_closure": 5, "sla_days": 3, "median_resolution_days": 4, "score": 61.2,
    "first_seen": "2026-08-10", "last_seen": "2026-11-28", "weekly": [1, 2],
    "rates": {"repeat_rate": 0.6, "sla_breach_rate": 0.4, "reopen_rate": 0.2},
    "drivers": [{"factor": "repeat_rate", "contribution": 18.0}],
    "recommended_intervention_en": "Preventive maintenance", "recommended_intervention_hi": "निवारक रखरखाव",
}


class FakeModels:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate_content(self, **_):
        self.calls += 1
        return SimpleNamespace(text=json.dumps(self.payload))


def _gemini_settings():
    return Settings(gemini_api_key="test-key", hash_salt="s")


def test_template_when_gemini_not_configured():
    result = Summarizer(Settings(hash_salt="s")).summarize(CLUSTER, [], "k")
    assert result["source"] == "template" and "Ashta" in result["summary_en"] and "हैंडपंप" in result["summary_hi"]


def test_gemini_output_is_sanitised_and_cached():
    payload = {"summary_en": "Issue recurs. Contact 9876543210", "summary_hi": "समस्या",
               "evidence": ["12 repeats"], "recommended_action": "Maintain pumps", "caveats": "Hypothesis"}
    summarizer = Summarizer(_gemini_settings())
    models = FakeModels(payload)
    summarizer._client = SimpleNamespace(models=models)
    first = summarizer.summarize(CLUSTER, ["sample"], "k1")
    second = summarizer.summarize(CLUSTER, ["sample"], "k1")
    assert first["source"] == "gemini" and "[PHONE]" in first["summary_en"]
    assert first is second and models.calls == 1


def test_falls_back_when_gemini_returns_bad_json():
    summarizer = Summarizer(_gemini_settings())
    summarizer._client = SimpleNamespace(models=FakeModels({"unexpected": True}))
    assert summarizer.summarize(CLUSTER, [], "k2")["source"] == "template"


class FailingModels:
    def __init__(self):
        self.calls = 0

    def generate_content(self, **_):
        self.calls += 1
        error = RuntimeError("boom")
        error.code = 400
        error.status = "INVALID_ARGUMENT"
        raise error


def test_failure_reports_reason_and_is_not_cached():
    summarizer = Summarizer(_gemini_settings())
    models = FailingModels()
    summarizer._client = SimpleNamespace(models=models)
    first = summarizer.summarize(CLUSTER, [], "k3")
    summarizer.summarize(CLUSTER, [], "k3")
    assert first["source"] == "template" and first["model"] == "template-v1"
    assert first["fallback_reason"] == "RuntimeError 400 INVALID_ARGUMENT"
    assert models.calls == 2  # retried, not served from cache


def test_empty_gemini_response_falls_back():
    summarizer = Summarizer(_gemini_settings())
    summarizer._client = SimpleNamespace(
        models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text=None)))
    result = summarizer.summarize(CLUSTER, [], "k4")
    assert result["source"] == "template" and "empty response" in result["fallback_reason"]
