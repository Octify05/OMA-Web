from services.name_finder import brand_in_text, largest_text_name
from services.ocr_service import OcrLine

BRANDS = ["Panadol Extra", "Panadol Paracetamol", "Panadol Cold & Flu", "Paramex", "Neo Rheumacyl", "Inza",
          "Bodrex", "Bodrexin"]


def test_full_variant_name_preferred():
    assert brand_in_text("PANADOL\nExtra 500 mg", BRANDS) == "Panadol Extra"


def test_brand_word_and_ocr_near_miss():
    assert brand_in_text("Meredakan sakit kepala\nPanadol", BRANDS) == "Panadol"
    assert brand_in_text("Paadol\nPanador", BRANDS) == "Panadol"
    assert brand_in_text("Bodrexin anak", BRANDS) == "Bodrexin"  # exact beats the near miss 'Bodrex'


def test_no_false_brand():
    assert brand_in_text("Neo vitamin C\nZETAMOL kaplet", BRANDS) == ""   # 'neo' alone is not Neo Rheumacyl
    assert brand_in_text("Inzo", BRANDS) == ""                            # short brands need an exact match
    assert brand_in_text("", BRANDS) == ""


def _l(text, h, y, conf=0.9):
    return OcrLine(text, conf, (0, y, 100, y + h))


def test_largest_text_joins_title_lines_and_strips_trademark():
    lines = [_l("ColdcoughTM", 120, 300), _l("Syrup", 110, 430), _l("Grape Flavor", 30, 700),
             _l("Rx Only", 30, 740), _l("Net Contents:", 30, 780), _l("Each 5 mL", 30, 820)]
    assert largest_text_name(lines) == "Coldcough Syrup"


def test_largest_text_needs_a_clear_size_difference():
    lines = [_l("ZETAMOL kaplet", 40, 0), _l("Alphacetin 500 mg", 40, 90), _l("Batch: AB1234", 40, 180)]
    assert largest_text_name(lines) == ""
    assert largest_text_name([OcrLine("Panadol", 0.9)]) == ""  # no boxes, no guess
