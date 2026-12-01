"""Text normalisation, language detection, shingling and PII redaction."""

from app.redaction import contains_pii, redact
from app.textproc import detect_language, jaccard, normalize, shingles, tokens


def test_normalize_converts_devanagari_digits_and_case():
    """Normalize converts devanagari digits and case."""
    assert normalize("  Ward २३  HANDPUMP ") == "ward 23 handpump"


def test_detect_language():
    """Detect language."""
    assert detect_language("हैंडपंप खराब है") == "hi"
    assert detect_language("Handpump is broken") == "en"
    assert detect_language("12345") == "en"


def test_tokens_keep_hindi_matras_and_drop_stopwords():
    """Tokens keep hindi matras and drop stopwords."""
    assert tokens("हैंडपंप खराब है") == ["हैंडपंप", "खराब"]
    assert "the" not in tokens("the pipeline is leaking")


def test_jaccard_bounds():
    """Jaccard bounds."""
    a = shingles("handpump broken in Rampur")
    assert jaccard(a, a) == 1.0
    assert jaccard(a, frozenset()) == 0.0
    assert 0 < jaccard(a, shingles("handpump broken in Khajuri")) < 1


def test_redacts_indian_identifiers():
    """Redacts indian identifiers."""
    text, counts = redact(
        "Call +91 98765 43210 or 9876543210, Aadhaar 2345 6789 0123, PAN ABCDE1234F, a@b.in"
    )
    assert (
        "98765" not in text
        and "2345 6789" not in text
        and "ABCDE1234F" not in text
        and "a@b.in" not in text
    )
    assert counts == {"PHONE": 2, "AADHAAR": 1, "PAN": 1, "EMAIL": 1}


def test_redacts_names_in_english_and_hindi():
    """Redacts names in english and hindi."""
    assert redact("My name is Sunita Verma and pipe leaks")[0] == "My name is [NAME] and pipe leaks"
    assert redact("मेरा नाम रमेश कुमार है")[0] == "मेरा नाम [NAME] है"


def test_redacts_devanagari_digit_phone_numbers():
    """Redacts devanagari digit phone numbers."""
    text, counts = redact("फोन ९८७६५४३२१०")
    assert "[PHONE]" in text and counts["PHONE"] == 1


def test_plain_complaint_is_untouched():
    """Plain complaint is untouched."""
    text = "Transformer burnt in Rampur for 5 days"
    assert redact(text) == (text, {})
    assert not contains_pii(text)
