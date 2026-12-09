"""Recognise a medicine package from its appearance with the trained YOLO26 detector.

The model (models/medicine_detector.pt, made by training/train_detector.py) knows 14 Indonesian
over-the-counter packages. A detection is a CANDIDATE name: it is never proof of what the product is,
and any medicine outside those 14 is either not found or given a wrong name.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from core.exceptions import OMAError

# Never let Ultralytics pip-install packages or call home from inside the app.
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("YOLO_VERBOSE", "false")

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "models" / "medicine_detector.pt"
CARD_PATH = ROOT / "models" / "medicine_detector.json"
MIN_CONFIDENCE = 0.5  # on the test split: 55 boxes for 56 packages, 0 wrong brands (models/medicine_detector.json)

# Dataset class name -> name shown to the user. The suffix (_bungkus = pack, _ecer = single strip)
# describes the packaging photographed, not the product, so it is left out.
DISPLAY_NAMES = {
    "bodrex_bungkus": "Bodrex",
    "bodrexin_bungkus": "Bodrexin",
    "decolgen_bungkus": "Decolgen",
    "intunalf_bungkus": "Intunal F",
    "inza_bungkus": "Inza",
    "neo rheumacyl_ecer": "Neo Rheumacyl",
    "oskadon_biasa_bungkus": "Oskadon",
    "oskadon_sp_bungkus": "Oskadon SP",
    "panadol extra_bungkus": "Panadol Extra",
    "panadol paracetamol_bungkus": "Panadol Paracetamol",
    "panadol_cold-Flu_bungkus": "Panadol Cold & Flu",
    "paramex_bungkus_luar": "Paramex",
    "procold_bungkus": "Procold",
    "ultraflu_bungkus": "Ultraflu",
}


class DetectorUnavailableError(OMAError):
    """The trained weights or the ultralytics package are missing."""


@dataclass(frozen=True)
class Detection:
    label: str          # dataset class name
    name: str           # display name
    confidence: float   # 0..1
    box: tuple[int, int, int, int]  # x1, y1, x2, y2 in pixels of the decoded image


def display_name(label: str) -> str:
    if label in DISPLAY_NAMES:
        return DISPLAY_NAMES[label]
    base = label
    for suffix in ("_bungkus_luar", "_bungkus", "_ecer"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return " ".join(w.capitalize() for w in base.replace("_", " ").replace("-", " ").split())


def known_medicines() -> list[str]:
    return sorted(DISPLAY_NAMES.values())


def model_card() -> dict | None:
    try:
        return json.loads(CARD_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_model = None


def _get_model():
    global _model
    if _model is None:
        if not MODEL_PATH.is_file():
            raise DetectorUnavailableError("The package recognition model is not available (models/medicine_detector.pt).")
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise DetectorUnavailableError("Install ultralytics for package recognition.") from e
        _model = YOLO(str(MODEL_PATH))
    return _model


def _decode(image_bytes: bytes):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise OMAError("The image could not be read.")
    return img


def detect(image_bytes: bytes, min_conf: float = MIN_CONFIDENCE) -> list[Detection]:
    """Packages found in an already-validated image, most confident first. Empty list = nothing recognised."""
    model = _get_model()
    result = model.predict(_decode(image_bytes), conf=min_conf, imgsz=640, device="cpu", verbose=False)[0]
    found = []
    for cls, conf, xyxy in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist(), result.boxes.xyxy.tolist()):
        label = str(result.names[int(cls)])
        found.append(Detection(label, display_name(label), float(conf), tuple(int(v) for v in xyxy)))
    return sorted(found, key=lambda d: d.confidence, reverse=True)
