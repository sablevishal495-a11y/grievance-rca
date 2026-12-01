"""Runtime configuration, read once from environment variables.

Secrets (API keys, salts) are never hard-coded; on Cloud Run they should be
injected from Secret Manager as environment variables.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class Settings:  # pylint: disable=too-many-instance-attributes  # one field per env var
    """Immutable application settings."""

    shadow_mode: bool = True
    seed_sample_data: bool = True
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    use_vertex_ai: bool = False
    gcp_project: str | None = None
    gcp_location: str = "asia-south1"
    firestore_enabled: bool = False
    hash_salt: str = ""
    rate_limit_per_minute: int = 60
    max_body_bytes: int = 1_000_000
    repeat_window_days: int = 30
    near_duplicate_threshold: float = 0.5
    min_cluster_size: int = 5
    ingest_token: str | None = None
    max_records: int = 50_000
    max_officer_docs: int = 2_000

    @property
    def gemini_enabled(self) -> bool:
        """True when a Gemini backend (API key or Vertex AI) is configured."""
        return bool(self.gemini_api_key) or (self.use_vertex_ai and bool(self.gcp_project))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build settings from the environment (cached for the process lifetime)."""
    return Settings(
        shadow_mode=_env_bool("SHADOW_MODE", True),
        seed_sample_data=_env_bool("SEED_SAMPLE_DATA", True),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        use_vertex_ai=_env_bool("USE_VERTEX_AI", False),
        gcp_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
        gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "asia-south1"),
        firestore_enabled=_env_bool("FIRESTORE_ENABLED", False),
        # A random per-process salt is safe for the demo; set HASH_SALT from
        # Secret Manager in production so complainant hashes are stable.
        hash_salt=os.getenv("HASH_SALT") or secrets.token_hex(16),
        rate_limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", 60, 1, 10_000),
        max_body_bytes=_env_int("MAX_BODY_BYTES", 1_000_000, 1_024, 10_000_000),
        # Bulk ingest is disabled unless a token is configured (Secret Manager / Vercel secret).
        ingest_token=os.getenv("INGEST_TOKEN") or None,
        max_records=_env_int("MAX_RECORDS", 50_000, 1_000, 1_000_000),
        max_officer_docs=_env_int("MAX_OFFICER_DOCS", 2_000, 10, 100_000),
    )
