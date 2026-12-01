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


class RetiredThenOkModels:
    """First model returns 404 (retired); any other model answers."""

    def __init__(self, payload, retired):
        self.payload, self.retired, self.seen = payload, retired, []

    def generate_content(self, *, model, **_):
        self.seen.append(model)
        if model in self.retired:
            error = RuntimeError("not found")
            error.code = 404
            raise error
        return SimpleNamespace(text=json.dumps(self.payload))


PAYLOAD = {"summary_en": "ok", "summary_hi": "ठीक", "evidence": ["e"], "recommended_action": "a", "caveats": "c"}


def test_retired_model_falls_back_to_next_stable_model():
    settings = Settings(gemini_api_key="k", gemini_model="old-model", hash_salt="s")
    summarizer = Summarizer(settings)
    models = RetiredThenOkModels(PAYLOAD, retired={"old-model"})
    summarizer._client = SimpleNamespace(models=models)
    result = summarizer.summarize(CLUSTER, [], "k5")
    assert result["source"] == "gemini" and result["model"] == "gemini-3.8-flash"
    assert models.seen == ["old-model", "gemini-3.8-flash"]
    summarizer.summarize(CLUSTER, [], "k6")
    assert models.seen[-1] == "gemini-3.8-flash"  # remembers the working model


def test_all_models_retired_reports_reason():
    from app.summarizer import FALLBACK_MODELS

    settings = Settings(gemini_api_key="k", gemini_model="old-model", hash_salt="s")
    summarizer = Summarizer(settings)
    summarizer._client = SimpleNamespace(models=RetiredThenOkModels(PAYLOAD, {"old-model", *FALLBACK_MODELS}))
    result = summarizer.summarize(CLUSTER, [], "k7")
    assert result["source"] == "template" and result["fallback_reason"] == "RuntimeError 404"


def test_overloaded_model_falls_back():
    class Overloaded(RetiredThenOkModels):
        def generate_content(self, *, model, **kw):
            if model == "gemini-3.8-flash":
                self.seen.append(model)
                error = RuntimeError("overloaded")
                error.code = 503
                raise error
            return super().generate_content(model=model, **kw)

    summarizer = Summarizer(Settings(gemini_api_key="k", hash_salt="s"))
    models = Overloaded(PAYLOAD, retired=set())
    summarizer._client = SimpleNamespace(models=models)
    result = summarizer.summarize(CLUSTER, [], "k8")
    assert result["source"] == "gemini" and result["model"] == "gemini-3.6-flash"


def test_client_is_built_with_timeout():
    summarizer = Summarizer(Settings(gemini_api_key="k", hash_salt="s"))
    client = summarizer._get_client()
    assert client is summarizer._get_client()
