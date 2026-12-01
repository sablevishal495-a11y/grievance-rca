"""Shared pytest fixtures: application clients built with test settings."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture(name="settings")
def fixture_settings() -> Settings:
    """Test settings: fixed salt and a rate limit high enough for the suite."""
    return Settings(hash_salt="test-salt", rate_limit_per_minute=1000)


@pytest.fixture(name="client")
def fixture_client(settings: Settings) -> Iterator[TestClient]:
    """Fresh app per test (safe for tests that write)."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture(name="seeded_client", scope="module")
def fixture_seeded_client() -> Iterator[TestClient]:
    """Shared read-only client (analysis runs once per module)."""
    with TestClient(
        create_app(Settings(hash_salt="test-salt", rate_limit_per_minute=1000))
    ) as test_client:
        yield test_client
