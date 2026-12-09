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


# Composition lines modelled on a US syrup label and an Indonesian kaplet label (text only).
SYRUP = """DOSAGE AND ADMINISTRATION:
Adults: 1 to 2 teaspoonfuls (5
to 10 mL)
Each 5 mL (one teaspoon ful) for oral
administration contains:
Dhydrocodeine Bitartrate* USP 7.5 mg
Chlorpheniramine Maleate, USP 2 mg
Pseudoephedrine Hydrochloride, USP.15 mg
Net Contents:
16 fl.oz. (one pint) 473 mL"""


def test_ingredients_from_composition_lines():
    p = parse_label_text(SYRUP)
    assert p.ingredients == [("Dhydrocodeine Bitartrate", "7.5 mg"), ("Chlorpheniramine Maleate", "2 mg"),
                             ("Pseudoephedrine Hydrochloride", "15 mg")]
    assert p.fields.active_ingredients == ["Dhydrocodeine Bitartrate", "Chlorpheniramine Maleate",
                                           "Pseudoephedrine Hydrochloride"]
    assert p.fields.strength == "7.5 mg + 2 mg + 15 mg"


def test_dosing_and_pack_size_are_not_strength():
    # Regression: "10 ml" from "5 to 10 mL" was shown as the strength.
    p = parse_label_text("Adults: 1 to 2 teaspoonfuls (5\nto 10 mL)\nNet Contents 473 mL")
    assert p.fields.strength == "" and p.ingredients == []


def test_indonesian_composition_same_line():
    assert parse_label_text("Tiap kaplet mengandung: Paracetamol 500 mg").ingredients == [("Paracetamol", "500 mg")]
    assert parse_label_text(TEXT).ingredients == [("Alphacetin", "500 mg")]


def test_brand_and_strength_alone_is_not_an_ingredient():
    # No composition cue, no USP/BP mark, no salt name: could just as well be "Brand 500 mg".
    p = parse_label_text("ZETAMOL kaplet\nAlphacetin 500 mg\nBatch: AB1234")
    assert p.ingredients == [] and p.fields.strength == "500 mg"
