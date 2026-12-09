"""Package detector: unit tests with a stub model, pipeline wiring, and an accuracy check on the real model
(skipped when the weights, ultralytics or the local dataset copy are missing)."""
from datetime import date
from pathlib import Path

import pytest

from services import detection_service as ds
from services import scan_pipeline
from services.detection_service import Detection, DetectorUnavailableError
from services.label_parser import parse_label_text

ROOT = Path(__file__).resolve().parents[1]
TEST_SPLIT = ROOT / "data" / "datasets" / "medicine_detection" / "test"


def _png() -> bytes:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    return cv2.imencode(".png", np.full((64, 64, 3), 255, np.uint8))[1].tobytes()


class _Tensorish(list):
    def tolist(self):
        return list(self)


class _Boxes:
    def __init__(self, rows):
        self.cls = _Tensorish(r[0] for r in rows)
        self.conf = _Tensorish(r[1] for r in rows)
        self.xyxy = _Tensorish(r[2] for r in rows)


class _FakeModel:
    """Returns fixed boxes, but applies the confidence threshold like the real predict()."""
    names = {0: "panadol extra_bungkus", 1: "paramex_bungkus_luar"}

    def __init__(self, rows):
        self.rows = rows

    def predict(self, _img, conf, **_):
        res = type("R", (), {})()
        res.names, res.boxes = self.names, _Boxes([r for r in self.rows if r[1] >= conf])
        return [res]


def test_display_names_cover_every_trained_class():
    card = ds.model_card()
    if card is None:
        pytest.skip("models/medicine_detector.json not present")
    assert set(card["classes"].values()) == set(ds.DISPLAY_NAMES)


def test_display_name_fallback_strips_packaging_suffix():
    assert ds.display_name("new brand_bungkus_luar") == "New Brand"
    assert ds.display_name("some-med_ecer") == "Some Med"


def test_detect_applies_threshold_and_sorts(monkeypatch):
    rows = [(1, 0.62, [1, 2, 30, 40]), (0, 0.91, [5, 5, 50, 50]), (1, 0.3, [0, 0, 9, 9])]
    monkeypatch.setattr(ds, "_model", _FakeModel(rows))
    found = ds.detect(_png())
    assert [(d.name, round(d.confidence, 2)) for d in found] == [("Panadol Extra", 0.91), ("Paramex", 0.62)]
    assert found[0].box == (5, 5, 50, 50)


def test_missing_weights_raise_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(ds, "_model", None)
    monkeypatch.setattr(ds, "MODEL_PATH", tmp_path / "missing.pt")
    with pytest.raises(DetectorUnavailableError):
        ds.detect(_png())


def _stub_ocr(monkeypatch, raw: str):
    monkeypatch.setattr(scan_pipeline, "scan_with_details", lambda b, m: (parse_label_text(raw), [], 0))


def test_pipeline_sets_candidate_name_and_text_agreement(monkeypatch):
    _stub_ocr(monkeypatch, "PANADOL\nExtra 500 mg")
    monkeypatch.setattr(ds, "detect", lambda b: [Detection("panadol extra_bungkus", "Panadol Extra", 0.9, (0, 0, 1, 1))])
    rep = scan_pipeline.run_scan(b"img", 10, today=date(2026, 1, 1))
    assert rep.detector_ran and rep.parsed.fields.brand_name == "Panadol Extra"
    assert rep.name_in_text is True


def test_pipeline_reports_several_different_packages(monkeypatch):
    _stub_ocr(monkeypatch, "")
    monkeypatch.setattr(ds, "detect", lambda b: [Detection("a", "Paramex", 0.9, (0, 0, 1, 1)),
                                                 Detection("b", "Procold", 0.7, (0, 0, 1, 1))])
    rep = scan_pipeline.run_scan(b"img", 10)
    assert rep.parsed.fields.brand_name == "Paramex" and rep.name_in_text is False
    assert any("Procold" in n for n in rep.notes)


def test_pipeline_survives_detector_unavailable_or_crash(monkeypatch):
    _stub_ocr(monkeypatch, "Alphacetin 500 mg")

    def unavailable(_b):
        raise DetectorUnavailableError("no model")

    def crash(_b):
        raise RuntimeError("boom")

    for fn in (unavailable, crash):
        monkeypatch.setattr(ds, "detect", fn)
        rep = scan_pipeline.run_scan(b"img", 10)
        assert rep.parsed.fields.strength == "500 mg"  # OCR result kept
        assert rep.parsed.fields.brand_name == "" and not rep.detector_ran and rep.notes


def test_nothing_recognised_leaves_name_empty(monkeypatch):
    _stub_ocr(monkeypatch, "ZETAMOL kaplet")
    monkeypatch.setattr(ds, "detect", lambda b: [])
    rep = scan_pipeline.run_scan(b"img", 10)
    assert rep.detector_ran and rep.parsed.fields.brand_name == "" and rep.detections == []


def test_real_model_on_held_out_photos():
    """Regression floor for the trained weights: 34/37 named correctly at the app threshold when added, 0 wrong."""
    pytest.importorskip("ultralytics")
    if not (ds.MODEL_PATH.is_file() and TEST_SPLIT.is_dir()):
        pytest.skip("trained weights or data/datasets copy not present (run training/prepare_dataset.py)")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(ds, "_model", None)  # load the real weights, not a stub from another test
    names = ds.model_card()["classes"]
    right = wrong = total = 0
    for img in sorted((TEST_SPLIT / "images").iterdir()):
        truth = [names[l.split()[0]] for l in (TEST_SPLIT / "labels" / (img.stem + ".txt")).read_text().splitlines()
                 if l.strip()]
        if len(truth) != 1:
            continue
        found = ds.detect(img.read_bytes())
        total += 1
        right += bool(found) and found[0].label == truth[0]
        wrong += bool(found) and found[0].label != truth[0]
    monkeypatch.undo()
    assert total >= 30
    assert right / total >= 0.85
    assert wrong <= 1


def test_name_from_label_text_when_package_not_recognised(monkeypatch):
    _stub_ocr(monkeypatch, "Paadol\nPanador")
    monkeypatch.setattr(ds, "detect", lambda b: [])
    rep = scan_pipeline.run_scan(b"img", 10)
    assert rep.parsed.fields.brand_name == "Panadol" and rep.name_source == "label_text"


def test_detector_name_wins_over_text(monkeypatch):
    _stub_ocr(monkeypatch, "Paramex")
    monkeypatch.setattr(ds, "detect", lambda b: [Detection("panadol extra_bungkus", "Panadol Extra", 0.8, (0, 0, 1, 1))])
    rep = scan_pipeline.run_scan(b"img", 10)
    assert rep.parsed.fields.brand_name == "Panadol Extra" and rep.name_source == "detector"
