"""Orchestrates a scan: validate -> OpenCV -> EasyOCR -> parse -> package detector -> expiry -> corpus candidates.
UI-independent. Nothing here confirms identity or verifies BPOM."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.engine import Engine

from data_pipeline.normalizer import normalize_text
from services import detection_service, drug_search, name_finder
from services.detection_service import Detection, DetectorUnavailableError
from services.expiry_service import ExpiryResult, expiry_status, parse_expiry
from services.label_parser import ParsedLabel
from services.medicine_data import MedicineData, normalize_nie
from services.ocr_service import OcrLine, scan_with_details

# Registry (BPOM) verification is not available: no verified dataset / official source yet.
BPOM_STATUS = "pending"
_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")


@dataclass
class ScanReport:
    parsed: ParsedLabel
    lines: list[OcrLine]
    expiry: ExpiryResult
    candidates: list[drug_search.DrugSummary] = field(default_factory=list)
    avg_confidence: float | None = None
    rotation: int = 0
    elapsed_s: float = 0.0
    bpom_status: str = BPOM_STATUS
    notes: list[str] = field(default_factory=list)
    detections: list[Detection] = field(default_factory=list)
    detector_ran: bool = False
    name_in_text: bool = False  # the detected brand word also appears in the OCR text
    name_source: str = ""  # "detector" | "label_text" (known brand in OCR text) | "largest_text" | ""
    # Registration number read from the label, looked up exactly in the BPOM register snapshot:
    # "found" | "not_found" | "unchecked" (number read, data unavailable) | "" (no number read).
    # "found" means the number is in a third-party snapshot; it never proves the pack is genuine.
    nie_lookup: str = ""
    nie_match: drug_search.DrugSummary | None = None


def _detect_package(image_bytes: bytes, rep: ScanReport) -> None:
    """Fill rep.detections and the candidate medicine name. Detector problems never break the scan."""
    try:
        rep.detections = detection_service.detect(image_bytes)
        rep.detector_ran = True
    except DetectorUnavailableError as e:
        rep.notes.append(str(e))
        return
    except Exception:
        logging.getLogger("oma.scan").exception("Package detector failed")
        rep.notes.append("Package recognition failed; the medicine name could not be recognised from the image.")
        return
    if not rep.detections:
        return
    top = rep.detections[0]
    rep.parsed.fields.brand_name = top.name
    rep.name_source = "detector"
    brand_word = normalize_text(top.name).split()[0]
    rep.name_in_text = brand_word in normalize_text(rep.parsed.raw_text).split()
    others = sorted({d.name for d in rep.detections[1:]} - {top.name})
    if others:
        rep.notes.append("More than one package recognised: " + ", ".join([top.name, *others]) + ". Check which name is right.")


def _name_from_text(rep: ScanReport) -> None:
    """No package recognised: look for a known brand in the OCR text, else take the largest text on the label."""
    brand = name_finder.brand_in_text(rep.parsed.raw_text, list(detection_service.DISPLAY_NAMES.values()))
    if brand:
        rep.parsed.fields.brand_name, rep.name_source = brand, "label_text"
        return
    big = name_finder.largest_text_name(rep.lines)
    if big:
        rep.parsed.fields.brand_name, rep.name_source = big, "largest_text"


MAX_CANDIDATES = 15


def _bpom_candidates(data: MedicineData, rep: ScanReport, tokens: list[str]) -> list[drug_search.DrugSummary]:
    """Possible matches from the BPOM data, strongest evidence first, without duplicates:
    1. the registration number read from the label (exact NIE match);
    2. the detector's class -> candidate NIEs (vision_yolo_class_to_bpom_nie.csv), a hint only;
    3. product names equal to a word or name read from the label.
    Nothing is picked automatically: all stay 'Needs review' candidates."""
    found: list[drug_search.DrugSummary] = []
    nie = normalize_nie(rep.parsed.fields.bpom_number)
    if nie:
        p = data.product(nie)
        rep.nie_lookup = "found" if p else "not_found"
        if p:
            rep.nie_match = drug_search.from_product(p, data.source)
            found.append(rep.nie_match)
    if rep.detections:
        found += [drug_search.from_product(p, data.source) for p in data.yolo_candidates(rep.detections[0].label)]
    found += drug_search.find_exact_names(data, tokens)
    seen: set[str] = set()
    unique = [c for c in found if not (c.id in seen or seen.add(c.id))]
    return unique[:MAX_CANDIDATES]


def run_scan(image_bytes: bytes, max_bytes: int, engine: Engine | None = None,
             today: date | None = None) -> ScanReport:
    """Raises InvalidUploadError / OMAError / OcrUnavailableError for the UI to show; never fakes output."""
    t0 = time.time()
    parsed, lines, rotation = scan_with_details(image_bytes, max_bytes)  # validates the upload first
    expiry = expiry_status(parse_expiry(parsed.expiry_text), today or date.today())
    rep = ScanReport(parsed=parsed, lines=lines, expiry=expiry, rotation=rotation,
                     avg_confidence=(sum(l.confidence for l in lines) / len(lines)) if lines else None)
    _detect_package(image_bytes, rep)
    if not rep.name_source:
        _name_from_text(rep)
    name = rep.parsed.fields.brand_name
    if normalize_nie(rep.parsed.fields.bpom_number):
        rep.nie_lookup = "unchecked"  # becomes found / not_found once the BPOM snapshot is searched
    if engine is not None and (lines or name or rep.nie_lookup):
        tokens = _WORD.findall(parsed.raw_text)
        if name:
            tokens += [name, name.split()[0]]
        try:
            if isinstance(engine, MedicineData):
                rep.candidates = _bpom_candidates(engine, rep, tokens)
            else:
                rep.candidates = drug_search.find_exact_names(engine, tokens)
        except Exception:  # DB down must not break the scan result
            rep.notes.append("The medicine database could not be reached; matching was skipped.")
    rep.elapsed_s = time.time() - t0
    return rep
