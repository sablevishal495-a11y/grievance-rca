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
    "Respond with JSON: {\"summary_en\": str, \"summary_hi\": str, \"evidence\": [str], "
    "\"recommended_action\": str, \"caveats\": str}."
)

# Stable Gemini models tried in order when a model is retired (404) or overloaded (429/5xx).
FALLBACK_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
RETRYABLE_CODES = frozenset({404, 429, 500, 503})
GEMINI_TIMEOUT_MS = 15_000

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
        f"{cluster['count']} complaints from {cluster['unique_complainants']} distinct complainants "
        f"between {cluster['first_seen']} and {cluster['last_seen']}.",
        f"{_pct(rates['repeat_rate'])} are repeats of an earlier complaint within 30 days.",
        f"{cluster['repeated_after_closure']} closed complaints were followed by a repeat "
        f"(possible closure without a lasting fix).",
        f"{_pct(rates['sla_breach_rate'])} exceeded the {cluster['sla_days']}-day service standard; "
        f"{_pct(rates['reopen_rate'])} of closures were reopened.",
    ]
    drivers = ", ".join(f"{d['factor'].replace('_', ' ')} (+{d['contribution']})" for d in top)
    return {
        "summary_en": (
            f"{cluster['root_cause_label_en']} is a recurring problem in {cluster['block']}, "
            f"{cluster['district']} ({cluster['category_label_en']}). Priority score "
            f"{cluster['score']}/100, driven mainly by {drivers}."
        ),
        "summary_hi": (
            f"{cluster['district']} जिले के {cluster['block']} में '{cluster['root_cause_label_hi']}' "
            f"({cluster['category_label_hi']}) की समस्या बार-बार आ रही है। प्राथमिकता अंक "
            f"{cluster['score']}/100 है; {cluster['count']} शिकायतों में से "
            f"{cluster['repeat_count']} दोहराई गई शिकायतें हैं।"
        ),
        "evidence": evidence,
        "recommended_action": cluster["recommended_intervention_en"],
        "recommended_action_hi": cluster["recommended_intervention_hi"],
        "caveats": "Rule-based summary; root cause is a hypothesis for officer review, not a finding.",
    }


class Summarizer:
    """Gemini-backed summariser with an LRU cache and safe fallback."""

    def __init__(self, settings: Settings, cache_size: int = 128) -> None:
        self._settings = settings
        self._client: Any = None
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()
        self._active_model: str | None = None  # last model that answered successfully

    @property
    def model_name(self) -> str:
        if not self._settings.gemini_enabled:
            return "template-v1"
        return self._active_model or self._settings.gemini_model

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai  # optional dependency, imported lazily
            from google.genai import types

            # Bound each call so fallbacks fit inside the serverless time limit.
            http_options = types.HttpOptions(timeout=GEMINI_TIMEOUT_MS)
            if self._settings.use_vertex_ai:
                self._client = genai.Client(vertexai=True, project=self._settings.gcp_project,
                                            location=self._settings.gcp_location, http_options=http_options)
            else:
                self._client = genai.Client(api_key=self._settings.gemini_api_key, http_options=http_options)
        return self._client

    def _call_gemini(self, cluster: dict[str, Any], samples: list[str]) -> dict[str, Any]:
        from google.genai import types

        facts = {k: cluster[k] for k in (
            "district", "block", "category_label_en", "root_cause_label_en", "count",
            "unique_complainants", "repeat_count", "repeated_after_closure", "sla_days",
            "median_resolution_days", "rates", "score", "recommended_intervention_en", "weekly")}
        prompt = (
            "Cluster statistics (JSON):\n" + json.dumps(facts, ensure_ascii=False) +
            "\n\nRedacted sample complaints:\n" + "\n".join(f"- {s}" for s in samples[:5])
        )
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            # Generous limit: on thinking models, reasoning tokens share this
            # budget and must not truncate the JSON answer.
            max_output_tokens=8192,
            response_mime_type="application/json",
        )
        response = None
        last_error: Exception | None = None
        for model in self._candidate_models():
            try:
                response = self._get_client().models.generate_content(
                    model=model, contents=prompt, config=config)
            except Exception as exc:
                # Retired (404) or overloaded/rate-limited (429/5xx) models are
                # skipped: each model has separate capacity. Other errors
                # (bad key, bad request) are not retried.
                if getattr(exc, "code", None) in RETRYABLE_CODES:
                    logger.warning("Gemini model %s returned %s; trying fallback", model, getattr(exc, "code", None))
                    last_error = exc
                    continue
                raise
            self._active_model = model
            break
        if response is None:
            if last_error is not None:
                raise last_error
            raise LookupError("No Gemini model configured")
        if not response.text:
            raise ValueError("Gemini returned an empty response")
        data: dict[str, Any] = json.loads(response.text)
        required = {"summary_en", "summary_hi", "evidence", "recommended_action", "caveats"}
        if not required.issubset(data):
            raise ValueError("Gemini response missing fields")
        return data

    def _candidate_models(self) -> list[str]:
        """Configured model first, then stable fallbacks (model IDs get retired)."""
        ordered = [self._active_model, self._settings.gemini_model, *FALLBACK_MODELS]
        return list(dict.fromkeys(m for m in ordered if m))

    @staticmethod
    def _sanitize(value: Any) -> Any:
        if isinstance(value, str):
            return redact(value)[0][:1500]
        if isinstance(value, list):
            return [Summarizer._sanitize(v) for v in value[:8]]
        return value

    def summarize(self, cluster: dict[str, Any], samples: list[str], cache_key: str) -> dict[str, Any]:
        """Return a summary dict with ``source`` = "gemini" or "template"."""
        with self._lock:
            if cache_key in self._cache:
                self._cache.move_to_end(cache_key)
                return self._cache[cache_key]

        result: dict[str, Any] = template_summary(cluster)
        source, model, fallback_reason = "template", "template-v1", None
        if self._settings.gemini_enabled:
            try:
                generated = self._call_gemini(cluster, samples)
                result = {**result, **{k: self._sanitize(v) for k, v in generated.items()
                                       if k in {"summary_en", "summary_hi", "evidence",
                                                "recommended_action", "caveats"}}}
                source, model = "gemini", self.model_name
            except Exception as exc:  # noqa: BLE001 - any model failure falls back safely
                logger.exception("Gemini summary failed; using template fallback")
                fallback_reason = _describe_error(exc)
        result = {**result, "source": source, "model": model, "disclaimer": DISCLAIMER}
        if fallback_reason:
            result["fallback_reason"] = fallback_reason

        # Only cache successful model output (or template-only mode), so a
        # transient Gemini failure is retried on the next request.
        if source == "gemini" or not self._settings.gemini_enabled:
            with self._lock:
                self._cache[cache_key] = result
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return result


def _describe_error(exc: Exception) -> str:
    """Short, secret-free description of a model failure (type and HTTP status only)."""
    parts = [type(exc).__name__]
    for attr in ("code", "status"):
        value = getattr(exc, attr, None)
        if value is not None:
            parts.append(str(value))
    if isinstance(exc, ValueError):  # includes JSONDecodeError; our own messages only
        parts.append(redact(str(exc))[0][:120])
    return " ".join(parts)
