"""Personal-data redaction applied to every grievance text at ingest.

Raw identifiers never reach storage, analytics, the LLM or the UI. Redaction
is pattern based and deliberately conservative (it prefers over-redaction).
"""

from __future__ import annotations

import re
from collections import Counter

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Order matters: more specific patterns run first.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("PHONE", re.compile(r"(?<![\d+])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
    ("NUMBER", re.compile(r"(?<!\d)\d{8,}(?!\d)")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
)

_NAME_EN = re.compile(r"(?i:\bmy name is|\bname\s*[:\-])\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)")
_NAME_HI = re.compile(
    r"((?:मेरा|मेरी|पिता का|पति का) नाम)\s+"
    r"([\u0900-\u097F]+(?:\s+(?!है(?:\s|$|[।,.]))[\u0900-\u097F]+)?)"
)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return the redacted text and a count of redactions per entity type."""
    counts: Counter[str] = Counter()
    out = text.translate(_DEVANAGARI_DIGITS)
    for label, pattern in _PATTERNS:
        out, n = pattern.subn(f"[{label}]", out)
        counts[label] += n

    out, n = _NAME_EN.subn(lambda m: m.group(0)[: m.start(1) - m.start(0)] + "[NAME]", out)
    counts["NAME"] += n
    out, n = _NAME_HI.subn(lambda m: f"{m.group(1)} [NAME]", out)
    counts["NAME"] += n
    return out, {k: v for k, v in counts.items() if v}


def contains_pii(text: str) -> bool:
    """True if any redaction pattern still matches (used as an output guard)."""
    return bool(redact(text)[1])
