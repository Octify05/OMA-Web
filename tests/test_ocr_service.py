import pytest

from core.exceptions import InvalidUploadError
from services import ocr_service
from services.ocr_service import OcrLine, scan_label

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class _FakeReader:
    def __init__(self, results):
        self._r = results

    def readtext(self, _img):
        return self._r


def _patch(monkeypatch, results):
    monkeypatch.setattr(ocr_service, "preprocess", lambda b: object())
    monkeypatch.setattr(ocr_service, "_get_reader", lambda *a, **k: _FakeReader(results))


def test_invalid_upload_rejected_before_ocr(monkeypatch):
    _patch(monkeypatch, [])
    with pytest.raises(InvalidUploadError):
        scan_label(b"GIF89a....", 1000)


def test_low_confidence_lines_dropped_and_text_parsed(monkeypatch):
    # Synthetic OCR output (invented product).
    _patch(monkeypatch, [(None, "Alphacetin 500 mg", 0.9), (None, "noise", 0.1), (None, "EXP 03/2027", 0.8)])
    lines = ocr_service.read_lines(PNG, 1000)
    assert [l.text for l in lines] == ["Alphacetin 500 mg", "EXP 03/2027"]
    p = scan_label(PNG, 1000)
    assert p.fields.strength == "500 mg" and "03/2027" in p.expiry_text


def test_low_average_confidence_warns(monkeypatch):
    _patch(monkeypatch, [(None, "Alphacetin 500 mg", 0.35), (None, "tablet", 0.4)])
    assert any("Low OCR confidence" in w for w in scan_label(PNG, 1000).warnings)


def test_opencv_preprocess_real_image():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    img = np.full((3000, 2000, 3), 255, np.uint8)
    cv2.putText(img, "500 mg", (100, 500), cv2.FONT_HERSHEY_SIMPLEX, 5, (0, 0, 0), 8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    out = ocr_service.preprocess(buf.tobytes(), max_side=1600)
    assert out.ndim == 2 and max(out.shape) == 1600
    with pytest.raises(Exception):
        ocr_service.preprocess(b"not an image")


def test_decompression_bomb_rejected_before_decode():
    # Regression BUG-002: tiny file, huge dimensions (20000x20000 grayscale).
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    ok, buf = cv2.imencode(".png", np.zeros((20000, 20000), np.uint8))
    assert ok and len(buf) < 5_000_000
    with pytest.raises(InvalidUploadError):
        ocr_service.preprocess(buf.tobytes())


def test_ocrline_dataclass():
    assert OcrLine("x", 0.5).confidence == 0.5


def test_auto_rotate_picks_best_orientation(monkeypatch):
    """BUG-003: garbage upright read -> rotations tried -> readable orientation wins."""
    pytest.importorskip("cv2")
    import numpy as np
    calls = {"n": 0}
    good = [OcrLine("Alphacetin 500 mg", 0.9), OcrLine("EXP 03/2027", 0.9)]
    bad = [OcrLine("9", 0.4), OcrLine("g", 0.4)]

    def fake_read(gray, min_conf=0.3):
        calls["n"] += 1
        return bad if calls["n"] != 3 else good   # 3rd read = second rotation (180)

    monkeypatch.setattr(ocr_service, "preprocess", lambda b: np.zeros((10, 10), np.uint8))
    monkeypatch.setattr(ocr_service, "_read_gray", fake_read)
    parsed, lines, rot = ocr_service.scan_with_details(PNG, 1000)
    assert rot == 180 and parsed.fields.strength == "500 mg" and any("rotated" in w for w in parsed.warnings)


def test_no_rotation_when_upright_read_is_useful(monkeypatch):
    import numpy as np
    monkeypatch.setattr(ocr_service, "preprocess", lambda b: np.zeros((10, 10), np.uint8))
    monkeypatch.setattr(ocr_service, "_read_gray", lambda g, m=0.3: [OcrLine("Alphacetin 500 mg", 0.9)])
    _, _, rot = ocr_service.scan_with_details(PNG, 1000)
    assert rot == 0


def _l(text, x1, y1, x2, y2, conf=0.9):
    return OcrLine(text, conf, (x1, y1, x2, y2))


def test_strength_box_joins_name_on_same_row_across_usp_box():
    lines = [_l("Dhydrocodeine Bitartrate*", 930, 1174, 1526, 1239), _l("USP", 1540, 1176, 1650, 1230),
             _l("7.5 mg", 1790, 1180, 1943, 1237), _l("to 10 mL)", 50, 1180, 400, 1240),
             _l("Chlorpheniramine Maleate, USP", 931, 1293, 1657, 1359), _l("2 mg", 1830, 1300, 1937, 1360)]
    texts = [l.text for l in ocr_service.merge_strength_boxes(lines)]
    assert "Dhydrocodeine Bitartrate* USP 7.5 mg" in texts
    assert "Chlorpheniramine Maleate, USP 2 mg" in texts
    assert "to 10 mL)" in texts and "7.5 mg" not in texts and "USP" not in texts  # other column untouched


def test_strength_box_not_joined_to_other_row_or_line_with_strength():
    lines = [_l("Paracetamol", 0, 0, 200, 40), _l("500 mg", 300, 100, 400, 140),     # different row
             _l("Ibuprofen 200 mg", 0, 200, 300, 240), _l("5 mg", 400, 200, 460, 240)]  # left already has one
    assert [l.text for l in ocr_service.merge_strength_boxes(lines)] == [l.text for l in lines]


def test_small_photo_is_enlarged_for_ocr():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    ok, buf = cv2.imencode(".png", np.full((388, 515, 3), 255, np.uint8))
    out = ocr_service.preprocess(buf.tobytes(), max_side=2000)
    assert max(out.shape) == round(515 * 3)  # capped at 3x


def test_noisy_rotation_does_not_replace_short_upright_read(monkeypatch):
    """Regression: an upright read 'Paadol' was replaced by a 180-degree read of noise with a higher raw score."""
    import numpy as np
    reads = iter([[OcrLine("Paadol", 0.62), OcrLine("Panador", 0.46)],        # upright, quality 6.9
                  [OcrLine("1", 0.38)], [OcrLine("Jopeued", 0.7), OcrLine("Dope", 0.9), OcrLine("4ed", 0.41)],
                  [OcrLine("1", 0.9)]])                                          # 180: quality 9.8 < 1.5 x 6.9
    monkeypatch.setattr(ocr_service, "preprocess", lambda b: np.zeros((10, 10), np.uint8))
    monkeypatch.setattr(ocr_service, "_read_gray", lambda g, m=0.3: next(reads))
    _, lines, rot = ocr_service.scan_with_details(PNG, 1000)
    assert rot == 0 and lines[0].text == "Paadol"


def test_confident_symbols_still_trigger_rotation(monkeypatch):
    """Regression: an enlarged sideways label read as '; %', '|', 'g' (avg confidence 0.69) skipped rotation."""
    import numpy as np
    good = [OcrLine("Alphacetin 500 mg", 0.75), OcrLine("EXP 03/2027", 0.98)]
    reads = iter([[OcrLine("; %", 0.74), OcrLine("|", 0.83), OcrLine("g", 0.49)], [], [], good])
    monkeypatch.setattr(ocr_service, "preprocess", lambda b: np.zeros((10, 10), np.uint8))
    monkeypatch.setattr(ocr_service, "_read_gray", lambda g, m=0.3: next(reads))
    parsed, _, rot = ocr_service.scan_with_details(PNG, 1000)
    assert rot == 270 and parsed.fields.strength == "500 mg"
