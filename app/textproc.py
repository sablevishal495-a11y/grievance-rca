"""Bilingual (Hindi/English) text normalisation helpers."""

from __future__ import annotations

import re
import unicodedata

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
_LETTER_RE = re.compile(r"[A-Za-zऀ-ॿ]")
_SPACE_RE = re.compile(r"\s+")
# \w alone misses Devanagari vowel signs (matras), so include the block.
_TOKEN_RE = re.compile(r"[0-9A-Za-z_ऀ-ॿ]+")

STOPWORDS = frozenset(
    {
        # English
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "in",
        "on",
        "of",
        "for",
        "to",
        "and",
        "or",
        "not",
        "no",
        "our",
        "my",
        "we",
        "i",
        "it",
        "this",
        "that",
        "since",
        "from",
        "with",
        "has",
        "have",
        "been",
        "be",
        "at",
        "by",
        "please",
        "sir",
        "madam",
        # Hindi
        "है",
        "हैं",
        "था",
        "थे",
        "की",
        "का",
        "के",
        "में",
        "से",
        "को",
        "पर",
        "और",
        "भी",
        "नहीं",
        "हम",
        "मेरा",
        "मेरी",
        "हमारे",
        "हमारा",
        "यह",
        "वह",
        "कृपया",
        "जी",
        "श्रीमान",
    }
)


def normalize(text: str) -> str:
    """Unicode-normalise, lowercase, convert Devanagari digits, collapse spaces."""
    text = unicodedata.normalize("NFC", text).translate(_DEVANAGARI_DIGITS).lower()
    return _SPACE_RE.sub(" ", text).strip()


def detect_language(text: str) -> str:
    """Return ``"hi"`` when most letters are Devanagari, otherwise ``"en"``."""
    letters = _LETTER_RE.findall(text)
    if not letters:
        return "en"
    devanagari = sum(1 for ch in letters if _DEVANAGARI_RE.match(ch))
    return "hi" if devanagari / len(letters) >= 0.4 else "en"


def tokens(text: str) -> list[str]:
    """Content tokens of normalised text, without stopwords."""
    return [t for t in _TOKEN_RE.findall(normalize(text)) if len(t) > 1 and t not in STOPWORDS]


def shingles(text: str, size: int = 3) -> frozenset[str]:
    """Character n-gram shingles; script-agnostic, so it works for Hindi too."""
    norm = " ".join(tokens(text))
    if len(norm) <= size:
        return frozenset({norm}) if norm else frozenset()
    return frozenset(norm[i : i + size] for i in range(len(norm) - size + 1))


def jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    """Jaccard similarity of two shingle sets (0 when either is empty)."""
    if not left or not right:
        return 0.0
    intersection = len(left & right)
    return intersection / (len(left) + len(right) - intersection)
