"""Tamper-evident audit log of model outputs and officer actions.

Each entry stores hashes of its input/output (not the content itself) and the
hash of the previous entry, forming a chain that ``verify`` can check. Entries
are also emitted as structured JSON logs, which Cloud Run forwards to Google
Cloud Logging automatically.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("audit")

GENESIS = "0" * 64


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class AuditEvent:
    """What happened, to which subject, by whom (a role or "system", never a person)."""

    event: str
    subject: str
    actor: str
    source: str
    input_payload: Any = None
    output_payload: Any = None


class AuditLog:
    """Bounded, thread-safe, hash-chained log of audit entries."""

    def __init__(self, max_entries: int = 5000) -> None:
        self._entries: deque[dict[str, Any]] = deque(maxlen=max_entries)
        self._lock = threading.Lock()
        self._last_hash = GENESIS

    def record(self, item: AuditEvent) -> dict[str, Any]:
        """Append an entry chained to the previous one; payloads are stored as hashes only."""
        with self._lock:
            entry: dict[str, Any] = {
                "seq": (self._entries[-1]["seq"] + 1) if self._entries else 1,
                "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                "event": item.event,
                "subject": item.subject,
                "actor": item.actor,
                "source": item.source,
                "input_hash": _digest(item.input_payload),
                "output_hash": _digest(item.output_payload),
                "prev_hash": self._last_hash,
            }
            entry["hash"] = _digest({k: v for k, v in entry.items() if k != "hash"})
            self._entries.append(entry)
            self._last_hash = entry["hash"]
        logger.info(json.dumps({"severity": "INFO", "message": "audit", **entry}))
        return entry

    def entries(self, limit: int = 100) -> list[dict[str, Any]]:
        """Most recent entries first."""
        with self._lock:
            return [dict(e) for e in list(self._entries)[-limit:][::-1]]

    def verify(self) -> bool:
        """Recompute the hash chain over all retained entries."""
        with self._lock:
            entries = list(self._entries)
        prev = entries[0]["prev_hash"] if entries else GENESIS
        for entry in entries:
            body = {k: v for k, v in entry.items() if k != "hash"}
            if entry["prev_hash"] != prev or _digest(body) != entry["hash"]:
                return False
            prev = entry["hash"]
        return True
