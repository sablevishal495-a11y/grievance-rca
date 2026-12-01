from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def settings() -> Settings:
    return Settings(hash_salt="test-salt", rate_limit_per_minute=1000)


@pytest.fixture()
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def seeded_client() -> Iterator[TestClient]:
    """Shared read-only client (analysis runs once per module)."""
    with TestClient(create_app(Settings(hash_salt="test-salt", rate_limit_per_minute=1000))) as test_client:
        yield test_client
