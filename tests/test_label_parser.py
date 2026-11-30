from services.label_parser import (extract_bpom, extract_dosage_form, extract_strengths,
                                   parse_label_text)

# Synthetic OCR text (invented), not a real product label.
TEXT = """ZETAMOL
Tiap kaplet mengandung Alphacetin 500 mg
Reg. No. DBL1234567890A1
Batch: AB1234
EXP 03/2027
"""


def test_bpom_extracted_and_ocr_digit_confusion_fixed():
    assert extract_bpom("No DBL12345678O0A1") == "DBL1234567800A1"
    assert extract_bpom("tidak ada nomor") == ""


def test_strengths_and_form():
    assert extract_strengths("120 mg/5 ml dan 500 MG") == ["120 mg/5ml", "500 mg"]
    assert extract_dosage_form("Tiap kaplet mengandung") == "kaplet"
    assert extract_dosage_form("xyz") == ""


def test_strength_not_joined_across_ocr_lines():
    # Regression BUG-001: garbage lines "87" / "g" must not become "87 g".
    assert extract_strengths("9\n87\ng") == []
    assert parse_label_text("9\n87\ng").fields.strength == ""


def test_parse_label_text_full():
    p = parse_label_text(TEXT)
    assert p.fields.bpom_number == "DBL1234567890A1"
    assert p.fields.strength == "500 mg" and p.fields.dosage_form == "kaplet"
    assert p.batch == "AB1234"
    assert "03/2027" in p.expiry_text


def test_empty_text_warns_and_guesses_nothing():
    p = parse_label_text("")
    assert not p.fields.bpom_number and not p.fields.strength and p.warnings
