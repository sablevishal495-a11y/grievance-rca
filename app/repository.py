"""Storage for officer reviews and interventions.

``MemoryRepository`` is used for local runs and tests. ``FirestoreRepository``
persists to Google Cloud Firestore when ``FIRESTORE_ENABLED=true`` (Cloud Run
authenticates through its service account; no keys in code).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Protocol

logger = logging.getLogger(__name__)

Doc = dict[str, Any]


class Repository(Protocol):
    backend: str

    def add(self, collection: str, doc_id: str, doc: Doc) -> None: ...
    def update(self, collection: str, doc_id: str, fields: Doc) -> Doc | None: ...
    def list(self, collection: str) -> list[Doc]: ...


class MemoryRepository:
    """Thread-safe in-process store."""

    backend = "memory"

    def __init__(self) -> None:
        self._data: dict[str, dict[str, Doc]] = {}
        self._lock = threading.Lock()

    def add(self, collection: str, doc_id: str, doc: Doc) -> None:
        with self._lock:
            self._data.setdefault(collection, {})[doc_id] = dict(doc)

    def update(self, collection: str, doc_id: str, fields: Doc) -> Doc | None:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            if doc is None:
                return None
            doc.update(fields)
            return dict(doc)

    def list(self, collection: str) -> list[Doc]:
        with self._lock:
            docs = [dict(d) for d in self._data.get(collection, {}).values()]
        return sorted(docs, key=lambda d: str(d.get("created_at", "")))


class FirestoreRepository:
    """Google Cloud Firestore-backed store (one collection per entity)."""

    backend = "firestore"

    def __init__(self, project: str | None) -> None:
        from google.cloud import firestore  # imported lazily: optional dependency

        self._client = firestore.Client(project=project)

    def add(self, collection: str, doc_id: str, doc: Doc) -> None:
        self._client.collection(collection).document(doc_id).set(doc)

    def update(self, collection: str, doc_id: str, fields: Doc) -> Doc | None:
        ref = self._client.collection(collection).document(doc_id)
        if not ref.get().exists:
            return None
        ref.update(fields)
        updated: Doc | None = ref.get().to_dict()
        return updated

    def list(self, collection: str) -> list[Doc]:
        query = self._client.collection(collection).order_by("created_at").limit(1000)
        return [doc.to_dict() for doc in query.stream()]


def create_repository(firestore_enabled: bool, project: str | None) -> Repository:
    """Firestore when enabled and importable, otherwise in-memory."""
    if firestore_enabled:
        try:
            return FirestoreRepository(project)
        except _firestore_setup_errors() as exc:
            logger.warning("Firestore unavailable (%s); falling back to in-memory storage", type(exc).__name__)
    return MemoryRepository()


def _firestore_setup_errors() -> tuple[type[BaseException], ...]:
    """Errors meaning "Firestore is not usable here": missing library or credentials."""
    errors: tuple[type[BaseException], ...] = (ImportError, OSError, ValueError)
    try:
        from google.auth.exceptions import GoogleAuthError
    except ImportError:
        return errors
    return (*errors, GoogleAuthError)
