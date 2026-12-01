"""Explainable bilingual cluster summaries via Google Gemini, with a
deterministic template fallback so the system works offline and in tests.

Guardrails
----------
* Only aggregate statistics and already-redacted sample texts are sent.
* The system instruction forbids naming or blaming individuals and limits
  recommendations to service-level, preventive actions.
* Model output is re-redacted and checked before it is returned.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import OrderedDict
from typing import Any

import httpx2  # google-genai's own HTTP transport (installed with the SDK)
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field, ValidationError

from .config import Settings
from .redaction import redact

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "You are a decision-support analyst for the Madhya Pradesh CM Helpline (181). "
    "You explain recurring grievance patterns to department officers. Rules: "
    "1) Use only the statistics and redacted sample complaints provided; do not invent numbers. "
    "2) Never name, identify, blame or recommend action against any complainant or officer. "
    "3) Recommend preventive, service-level interventions only. "
    "4) State uncertainty plainly. "
    'Respond with JSON: {"summary_en": str, "summary_hi": str, "evidence": [str], '
    '"recommended_action": str, "caveats": str}.'
)

# Stable Gemini models tried in order when a model is retired (404) or overloaded (429/5xx).
FALLBACK_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
RETRYABLE_CODES = frozenset({404, 429, 500, 502, 503, 504})
GEMINI_TIMEOUT_MS = 15_000

SUMMARY_FIELDS = frozenset(
    {"summary_en", "summary_hi", "evidence", "recommended_action", "caveats"}
)
SUMMARY_FACTS = (
    "district",
    "block",
    "category_label_en",
    "root_cause_label_en",
    "count",
    "unique_complainants",
    "repeat_count",
    "repeated_after_closure",
    "sla_days",
    "median_resolution_days",
    "rates",
    "score",
    "recommended_intervention_en",
    "weekly",
)


class GeminiSummary(BaseModel):
    """Structured output Gemini must return (also sent to the API as the response schema)."""

    summary_en: str = Field(description="2-3 sentence explanation for officers, in English")
    summary_hi: str = Field(description="The same explanation in Hindi")
    evidence: list[str] = Field(description="Facts from the statistics that support the summary")
    recommended_action: str = Field(description="One preventive, service-level intervention")
    caveats: str = Field(description="Uncertainty and limits of the evidence")


class GeminiUnavailableError(RuntimeError):
    """Gemini could not produce a valid summary; the template fallback is used."""


DISCLAIMER = (
    "Decision support only. No automated action is taken against complainants or officers; "
    "an authorised officer must review before acting."
)


def _pct(value: float) -> str:
    return f"{round(100 * value)}%"


def template_summary(cluster: dict[str, Any]) -> dict[str, Any]:
    """Deterministic, explainable summary built straight from cluster signals."""
    rates = cluster["rates"]
    top = [d for d in cluster["drivers"] if float(d["contribution"]) > 0][:3]
    evidence = [
        f"{cluster['count']} complaints from {cluster['unique_complainants']} distinct "
        f"complainants between {cluster['first_seen']} and {cluster['last_seen']}.",
        f"{_pct(rates['repeat_rate'])} are repeats of an earlier complaint within 30 days.",
        f"{cluster['repeated_after_closure']} closed complaints were followed by a repeat "
        f"(possible closure without a lasting fix).",
        f"{_pct(rates['sla_breach_rate'])} exceeded the {cluster['sla_days']}-day service "
        f"standard; {_pct(rates['reopen_rate'])} of closures were reopened.",
    ]
    drivers = ", ".join(f"{d['factor'].replace('_', ' ')} (+{d['contribution']})" for d in top)
    return {
        "summary_en": (
            f"{cluster['root_cause_label_en']} is a recurring problem in {cluster['block']}, "
            f"{cluster['district']} ({cluster['category_label_en']}). Priority score "
            f"{cluster['score']}/100, driven mainly by {drivers}."
        ),
        "summary_hi": (
            f"{cluster['district']} जिले के {cluster['block']} में "
            f"'{cluster['root_cause_label_hi']}' ({cluster['category_label_hi']}) की समस्या "
            "बार-बार आ रही है। प्राथमिकता अंक "
            f"{cluster['score']}/100 है; {cluster['count']} शिकायतों में से "
            f"{cluster['repeat_count']} दोहराई गई शिकायतें हैं।"
        ),
        "evidence": evidence,
        "recommended_action": cluster["recommended_intervention_en"],
        "recommended_action_hi": cluster["recommended_intervention_hi"],
        "caveats": (
            "Rule-based summary; root cause is a hypothesis for officer review, not a finding."
        ),
    }


class Summarizer:
    """Gemini-backed summariser with an LRU cache and safe fallback."""

    def __init__(self, settings: Settings, cache_size: int = 128, client: Any = None) -> None:
        """``client`` lets callers inject a Gemini client (or a test double)."""
        self._settings = settings
        self._client: Any = client
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()
        self._active_model: str | None = None  # last model that answered successfully

    @property
    def model_name(self) -> str:
        """Model that will answer next: the last working Gemini model, or the template."""
        if not self._settings.gemini_enabled:
            return "template-v1"
        return self._active_model or self._settings.gemini_model

    @property
    def client(self) -> Any:
        """The Gemini client, created on first use (AI Studio key or Vertex AI)."""
        if self._client is None:
            # Bound each call so fallbacks fit inside the serverless time limit.
            http_options = types.HttpOptions(timeout=GEMINI_TIMEOUT_MS)
            if self._settings.use_vertex_ai:
                self._client = genai.Client(
                    vertexai=True,
                    project=self._settings.gcp_project,
                    location=self._settings.gcp_location,
                    http_options=http_options,
                )
            else:
                self._client = genai.Client(
                    api_key=self._settings.gemini_api_key, http_options=http_options
                )
        return self._client

    def _call_gemini(self, cluster: dict[str, Any], samples: list[str]) -> dict[str, Any]:
        """Ask Gemini for a summary; raises GeminiUnavailableError on any failure."""
        facts = {k: cluster[k] for k in SUMMARY_FACTS}
        prompt = (
            "Cluster statistics (JSON):\n"
            + json.dumps(facts, ensure_ascii=False)
            + "\n\nRedacted sample complaints:\n"
            + "\n".join(f"- {s}" for s in samples[:5])
        )
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            # Generous limit: on thinking models, reasoning tokens share this
            # budget and must not truncate the JSON answer.
            max_output_tokens=8192,
            response_mime_type="application/json",
            response_schema=GeminiSummary,  # structured output: the model must fill every field
        )
        return _parse_summary(self._generate(prompt, config))

    def _generate(self, prompt: str, config: Any) -> str:
        """Try each candidate model; skip retired (404), rate-limited or overloaded ones."""
        last_error: Exception | None = None
        for model in self._candidate_models():
            try:
                response = self.client.models.generate_content(
                    model=model, contents=prompt, config=config
                )
            except errors.APIError as exc:
                if exc.code not in RETRYABLE_CODES:  # bad key / bad request: no point retrying
                    raise GeminiUnavailableError(_describe_error(exc)) from exc
                logger.warning("Gemini model %s returned %s; trying fallback", model, exc.code)
                last_error = exc
            except httpx2.HTTPError as exc:  # timeout or network failure: try the next model
                logger.warning(
                    "Gemini model %s unreachable (%s); trying fallback", model, type(exc).__name__
                )
                last_error = exc
            except (ValueError, RuntimeError) as exc:
                # The SDK raises these for unreadable responses (UnknownApiResponseError is a
                # ValueError) and for client/credential setup problems: not worth retrying.
                raise GeminiUnavailableError(_describe_error(exc)) from exc
            else:
                self._active_model = model
                if not response.text:
                    raise GeminiUnavailableError("empty response")
                return str(response.text)
        reason = _describe_error(last_error) if last_error else "no model configured"
        raise GeminiUnavailableError(reason) from last_error

    def _candidate_models(self) -> list[str]:
        """Configured model first, then stable fallbacks (model IDs get retired)."""
        ordered = [self._active_model, self._settings.gemini_model, *FALLBACK_MODELS]
        return list(dict.fromkeys(m for m in ordered if m))

    def summarize(
        self, cluster: dict[str, Any], samples: list[str], cache_key: str
    ) -> dict[str, Any]:
        """Return a summary dict with ``source`` = "gemini" or "template"."""
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        result: dict[str, Any] = {
            **template_summary(cluster),
            "source": "template",
            "model": "template-v1",
        }
        if self._settings.gemini_enabled:
            try:
                generated = self._call_gemini(cluster, samples)
            except GeminiUnavailableError as exc:
                logger.warning("Gemini summary unavailable (%s); using template fallback", exc)
                result["fallback_reason"] = str(exc)
            else:
                result.update(
                    {k: _sanitize(v) for k, v in generated.items() if k in SUMMARY_FIELDS}
                )
                result.update(source="gemini", model=self.model_name)
        result["disclaimer"] = DISCLAIMER

        # Cache model output (or template-only mode) but never a fallback, so a
        # transient Gemini failure is retried on the next request.
        if result["source"] == "gemini" or not self._settings.gemini_enabled:
            self._cache_put(cache_key, result)
        return result

    def _cache_get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            if key not in self._cache:
                return None
            self._cache.move_to_end(key)
            return self._cache[key]

    def _cache_put(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._cache[key] = value
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)


def _parse_summary(text: str) -> dict[str, Any]:
    """Validate the model's JSON reply against the expected summary fields."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GeminiUnavailableError("invalid JSON from model") from exc
    try:
        return GeminiSummary.model_validate(data).model_dump()
    except ValidationError as exc:
        raise GeminiUnavailableError("model response missing fields") from exc


def _sanitize(value: Any) -> Any:
    """Re-redact model output and bound its size (defence in depth)."""
    if isinstance(value, str):
        return redact(value)[0][:1500]
    if isinstance(value, list):
        return [_sanitize(v) for v in value[:8]]
    return value


def _describe_error(exc: Exception) -> str:
    """Short, secret-free description of a model failure (type and HTTP status only)."""
    parts = [type(exc).__name__]
    for attr in ("code", "status"):
        value = getattr(exc, attr, None)
        if value is not None:
            parts.append(str(value))
    return " ".join(parts)
