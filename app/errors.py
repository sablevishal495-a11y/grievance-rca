"""Domain errors, mapped to HTTP status codes in ``app.main``."""

from __future__ import annotations


class NotFoundError(LookupError):
    """A cluster or intervention id does not exist (HTTP 404)."""


class CapacityError(RuntimeError):
    """A write would exceed a configured storage limit (HTTP 507)."""
