"""Orchestrates a scan: validate -> OpenCV -> EasyOCR -> parse -> expiry -> corpus candidates.
UI-independent. Nothing here confirms identity or verifies BPOM."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.engine import Engine

from services import drug_search
from services.expiry_service import ExpiryResult, expiry_status, parse_expiry
from services.label_parser import ParsedLabel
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


def run_scan(image_bytes: bytes, max_bytes: int, engine: Engine | None = None,
             today: date | None = None) -> ScanReport:
    """Raises InvalidUploadError / OMAError / OcrUnavailableError for the UI to show; never fakes output."""
    t0 = time.time()
    parsed, lines, rotation = scan_with_details(image_bytes, max_bytes)
    expiry = expiry_status(parse_expiry(parsed.expiry_text), today or date.today())
    rep = ScanReport(parsed=parsed, lines=lines, expiry=expiry, rotation=rotation,
                     avg_confidence=(sum(l.confidence for l in lines) / len(lines)) if lines else None)
    if engine is not None and lines:
        tokens = _WORD.findall(parsed.raw_text)
        try:
            rep.candidates = drug_search.find_exact_names(engine, tokens)
        except Exception:  # DB down must not break the scan result
            rep.notes.append("Basis data obat tidak dapat dihubungi; pencocokan dilewati.")
    rep.elapsed_s = time.time() - t0
    return rep
