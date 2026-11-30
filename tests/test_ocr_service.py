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
    assert any("OCR rendah" in w for w in scan_label(PNG, 1000).warnings)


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
    assert rot == 180 and parsed.fields.strength == "500 mg" and any("diputar" in w for w in parsed.warnings)


def test_no_rotation_when_upright_read_is_useful(monkeypatch):
    import numpy as np
    monkeypatch.setattr(ocr_service, "preprocess", lambda b: np.zeros((10, 10), np.uint8))
    monkeypatch.setattr(ocr_service, "_read_gray", lambda g, m=0.3: [OcrLine("Alphacetin 500 mg", 0.9)])
    _, _, rot = ocr_service.scan_with_details(PNG, 1000)
    assert rot == 0
