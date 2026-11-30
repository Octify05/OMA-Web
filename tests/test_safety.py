import pytest

from core.exceptions import InvalidUploadError
from core.security import sanitize_text, validate_image_bytes
from services.explanation_validator import validate_explanation

EVIDENCE = {"S1": "Dewasa: 1 tablet 500 mg setiap 6 jam.", "S2": "Simpan di tempat sejuk."}


def test_supported_dose_passes():
    e = {"usage_instructions": {"explanation": "Dewasa minum 1 tablet 500 mg tiap 6 jam.", "sources": ["S1"]}}
    r = validate_explanation(e, EVIDENCE)
    assert r.ok and r.verification_status == "partially_verified"


def test_unsupported_dose_rejected():
    e = {"usage_instructions": {"explanation": "Minum 2 tablet 1000 mg.", "sources": ["S1"]}}
    r = validate_explanation(e, EVIDENCE)
    assert not r.ok and r.verification_status == "insufficient_evidence"


def test_missing_and_unknown_sources_rejected():
    assert not validate_explanation({"warnings": {"explanation": "Hati-hati.", "sources": []}}, EVIDENCE).ok
    assert not validate_explanation({"warnings": {"explanation": "Hati-hati.", "sources": ["S9"]}}, EVIDENCE).ok


def test_empty_explanation_is_insufficient():
    assert validate_explanation({}, EVIDENCE).verification_status == "insufficient_evidence"


def test_upload_validation():
    assert validate_image_bytes(b"\xff\xd8\xff\xe0abc", 1000) == "jpeg"
    assert validate_image_bytes(b"\x89PNG\r\n\x1a\nxx", 1000) == "png"
    for bad in (b"", b"GIF89a....", b"\xff\xd8\xff" + b"0" * 2000):
        with pytest.raises(InvalidUploadError):
            validate_image_bytes(bad, 1000)


def test_sanitize():
    assert sanitize_text("a\x00b \n  c") == "ab c"
