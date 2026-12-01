"""Gemini summaries: sanitising, caching, model fallback and template fallback."""

import json
from types import SimpleNamespace

import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import errors

from app.config import Settings
from app.main import create_app
from app.summarizer import FALLBACK_MODELS, Summarizer

CLUSTER = {
    "district": "Sehore",
    "block": "Ashta",
    "category_label_en": "Drinking water supply",
    "category_label_hi": "पेयजल आपूर्ति",
    "root_cause_label_en": "Hand-pump breakdown",
    "root_cause_label_hi": "हैंडपंप खराबी",
    "count": 20,
    "unique_complainants": 8,
    "repeat_count": 12,
    "repeated_after_closure": 5,
    "sla_days": 3,
    "median_resolution_days": 4,
    "score": 61.2,
    "first_seen": "2026-08-10",
    "last_seen": "2026-11-28",
    "weekly": [1, 2],
    "rates": {"repeat_rate": 0.6, "sla_breach_rate": 0.4, "reopen_rate": 0.2},
    "drivers": [{"factor": "repeat_rate", "contribution": 18.0}],
    "recommended_intervention_en": "Preventive maintenance",
    "recommended_intervention_hi": "निवारक रखरखाव",
}
PAYLOAD = {
    "summary_en": "ok",
    "summary_hi": "ठीक",
    "evidence": ["e"],
    "recommended_action": "a",
    "caveats": "c",
}
STATUS = {
    400: "INVALID_ARGUMENT",
    404: "NOT_FOUND",
    429: "RESOURCE_EXHAUSTED",
    503: "UNAVAILABLE",
    504: "DEADLINE_EXCEEDED",
}


def api_error(code: int) -> errors.APIError:
    """A real google-genai error, as the SDK raises it."""
    body = {"error": {"code": code, "message": "x", "status": STATUS[code]}}
    return errors.ServerError(code, body) if code >= 500 else errors.ClientError(code, body)


class FakeModels:  # pylint: disable=too-few-public-methods  # test double for client.models
    """Scripted Gemini backend: per-model outcome is an exception, None (empty) or a payload."""

    _USE_PAYLOAD = object()

    def __init__(self, outcomes=None, default=_USE_PAYLOAD):
        self.outcomes = outcomes or {}
        self.default = PAYLOAD if default is FakeModels._USE_PAYLOAD else default
        self.seen = []

    def generate_content(self, *, model, **_):
        """Mimic ``client.models.generate_content`` for one model."""
        self.seen.append(model)
        outcome = self.outcomes.get(model, self.default)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(
            text=None
            if outcome is None
            else outcome
            if isinstance(outcome, str)
            else json.dumps(outcome)
        )


def make(models: FakeModels, **settings) -> Summarizer:
    """Summarizer wired to a scripted Gemini backend."""
    return Summarizer(
        Settings(gemini_api_key="k", hash_salt="s", **settings),
        client=SimpleNamespace(models=models),
    )


def test_template_when_gemini_not_configured():
    """Template when gemini not configured."""
    result = Summarizer(Settings(hash_salt="s")).summarize(CLUSTER, [], "k")
    assert (
        result["source"] == "template"
        and "Ashta" in result["summary_en"]
        and "हैंडपंप" in result["summary_hi"]
    )
    assert "No automated action" in result["disclaimer"]


def test_gemini_output_is_sanitised_and_cached():
    """Gemini output is sanitised and cached."""
    models = FakeModels(default={**PAYLOAD, "summary_en": "Issue recurs. Contact 9876543210"})
    summarizer = make(models)
    first = summarizer.summarize(CLUSTER, ["sample"], "k1")
    second = summarizer.summarize(CLUSTER, ["sample"], "k1")
    assert first["source"] == "gemini" and "[PHONE]" in first["summary_en"]
    assert first is second and len(models.seen) == 1


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"unexpected": True}, "model response missing fields"),
        ("not json", "invalid JSON from model"),
        (None, "empty response"),
    ],
)
def test_bad_model_replies_fall_back(reply, reason):
    """Bad model replies fall back."""
    result = make(FakeModels(default=reply)).summarize(CLUSTER, [], "k2")
    assert result["source"] == "template" and result["model"] == "template-v1"
    assert result["fallback_reason"] == reason


def test_non_retryable_error_stops_and_is_not_cached():
    """Non retryable error stops and is not cached."""
    models = FakeModels(default=api_error(400))
    summarizer = make(models)
    first = summarizer.summarize(CLUSTER, [], "k3")
    summarizer.summarize(CLUSTER, [], "k3")
    assert first["fallback_reason"] == "ClientError 400 INVALID_ARGUMENT"
    assert len(models.seen) == 2  # one model per attempt, retried on the next request (not cached)


@pytest.mark.parametrize(
    "failure",
    [api_error(404), api_error(429), api_error(503), api_error(504), httpx2.ReadTimeout("slow")],
)
def test_retryable_failure_moves_to_next_model(failure):
    """Retryable failure moves to next model."""
    models = FakeModels({"old-model": failure})
    summarizer = make(models, gemini_model="old-model")
    result = summarizer.summarize(CLUSTER, [], "k4")
    assert result["source"] == "gemini" and result["model"] == FALLBACK_MODELS[0]
    assert models.seen == ["old-model", FALLBACK_MODELS[0]]
    summarizer.summarize(CLUSTER, [], "k5")
    assert models.seen[-1] == FALLBACK_MODELS[0]  # remembers the model that worked


def test_all_models_unavailable_reports_last_error():
    """All models unavailable reports last error."""
    models = FakeModels(default=api_error(503))
    result = make(models, gemini_model="old-model").summarize(CLUSTER, [], "k6")
    assert (
        result["source"] == "template"
        and result["fallback_reason"] == "ServerError 503 UNAVAILABLE"
    )
    assert models.seen == ["old-model", *FALLBACK_MODELS]


def test_client_is_built_once_with_timeout():
    """Client is built once with timeout."""
    summarizer = Summarizer(Settings(gemini_api_key="k", hash_salt="s"))
    first = summarizer.client
    assert summarizer.client is first


def test_cache_is_bounded():
    """Cache is bounded."""
    summarizer = Summarizer(Settings(hash_salt="s"), cache_size=2)
    first = {key: summarizer.summarize(CLUSTER, [], key) for key in ("a", "b", "c")}
    assert summarizer.summarize(CLUSTER, [], "c") is first["c"]  # still cached
    assert summarizer.summarize(CLUSTER, [], "a") is not first["a"]  # evicted (oldest)


@pytest.mark.parametrize(
    "failure",
    [
        errors.UnknownApiResponseError("not json"),
        ValueError("bad client config"),
        RuntimeError("Could not resolve API token from the environment"),
    ],
)
def test_sdk_setup_and_response_errors_fall_back_instead_of_500(failure):
    """Sdk setup and response errors fall back instead of 500."""
    result = make(FakeModels(default=failure)).summarize(CLUSTER, [], "k9")
    assert result["source"] == "template" and result["fallback_reason"] == type(failure).__name__


def test_summary_endpoint_never_500s_on_sdk_errors():
    """Summary endpoint never 500s on sdk errors."""
    settings = Settings(gemini_api_key="k", hash_salt="s")
    app = create_app(settings)
    with TestClient(app) as client:
        backend = FakeModels(default=errors.UnknownApiResponseError("html error page"))
        app.state.service.summarizer = Summarizer(settings, client=SimpleNamespace(models=backend))
        cid = client.get("/api/clusters?limit=1").json()[0]["id"]
        response = client.post(f"/api/clusters/{cid}/summary")
        assert response.status_code == 200
        assert response.json()["fallback_reason"] == "UnknownApiResponseError"
