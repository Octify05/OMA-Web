"""Synthetic TEST FIXTURES only (invented names) - not medicine data."""
from data_pipeline.normalizer import split_ingredients
from services.ingredient_checker import find_duplicate_ingredients, is_combination
from services.medicine_matching import Confidence, OcrFields, match_medicine

RECS = [
    {"medicine_id": 1, "brand_name": "Zetamol", "active_ingredients": ["alphacetin"],
     "strength": "500 mg", "dosage_form": "tablet", "bpom_number": "X1"},
    {"medicine_id": 2, "brand_name": "Zetamol", "active_ingredients": ["alphacetin"],
     "strength": "120mg/5ml", "dosage_form": "sirup", "bpom_number": "X2"},
    {"medicine_id": 3, "brand_name": "Qorvex", "active_ingredients": ["betadrine"],
     "strength": "10 mg", "dosage_form": "kapsul", "bpom_number": "X3"},
]


def test_exact_match_high_but_confirmation_required():
    r = match_medicine(OcrFields("Zetamol", ["alphacetin"], "500mg", "Tab"), RECS)
    assert r.confidence is Confidence.HIGH
    assert r.candidates[0].medicine_id == 1
    assert r.requires_confirmation


def test_different_strength_form_not_high():
    r = match_medicine(OcrFields("Zetamol", ["alphacetin"], "250mg", "tablet"), RECS)
    assert r.confidence is not Confidence.HIGH
    assert r.candidates[0].conflicts


def test_ambiguous_without_strength_is_medium():
    r = match_medicine(OcrFields("Zetamol"), RECS)
    assert r.confidence is Confidence.MEDIUM


def test_ocr_typo_still_ranks_correctly():
    r = match_medicine(OcrFields("Qorvax", ["betadrine"], "10mg", "kapsul"), RECS)
    assert r.candidates[0].medicine_id == 3


def test_garbage_is_low():
    assert match_medicine(OcrFields("xxxxxxx"), RECS).confidence is Confidence.LOW


def test_ingredient_split_and_duplicates():
    assert split_ingredients("Alphacetin 500 mg + Betadrine 10mg") == ["alphacetin", "betadrine"]
    assert is_combination(["a", "b"])
    out = find_duplicate_ingredients({"A": ["alphacetin"], "B": ["alphacetin", "betadrine"], "C": ["x"]})
    assert len(out) == 1 and out[0].ingredient == "alphacetin" and out[0].medicines == ("A", "B")
