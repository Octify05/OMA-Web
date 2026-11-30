from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.security import sanitize_text
from data_pipeline.normalizer import normalize_dosage_form, normalize_text
from services.expiry_service import parse_expiry
from services.medicine_matching import OcrFields

# BPOM registration: 2-3 letters (DBL, DTL, DKL, GKL, NA, ND...) + 10-13 digits + optional letters/digit.
# Spaces/OCR confusions are tolerated; the value is only a CANDIDATE, never verified here.
_BPOM = re.compile(r"\b(D[BTK]L|G[BTK]L|NA|NC|ND|MD|ML|SD|SL|TR|TI|POM)\s*[-:]?\s*([0-9OIl]{9,13})\s*([A-Z]\d?)?\b")
# [ \t] (not \s): a number and its unit must be on the SAME OCR line, never joined across lines.
_STRENGTH = re.compile(r"\b(\d{1,4}(?:[.,]\d{1,3})?)[ \t]*(mg|mcg|µg|g|ml|iu|%)(?:[ \t]*/[ \t]*(\d{1,3})?[ \t]*(ml|g|tablet|tab|kaplet))?\b", re.I)
_FORMS = ("tablet", "kaplet", "kapsul", "sirup", "sirop", "tetes", "drops", "krim", "salep",
          "suspensi", "injeksi", "caplet", "syrup", "cream", "ointment")
_EXPIRY_LINE = re.compile(r"\b(exp(?:ired?|\.)?|ed|kedaluwarsa|kadaluarsa|expiry)\b[^\n]{0,30}", re.I)
_BATCH = re.compile(r"\b(?:batch|bt|no\.?\s*bets?|lot)\b\s*[:.]?\s*([A-Z0-9]{3,12})\b", re.I)


@dataclass
class ParsedLabel:
    fields: OcrFields
    expiry_text: str = ""
    batch: str = ""
    raw_text: str = ""
    # Everything extracted from OCR is a candidate; the user must confirm/correct it.
    warnings: list[str] = field(default_factory=list)


def _fix_digits(s: str) -> str:
    return s.translate(str.maketrans({"O": "0", "I": "1", "l": "1"}))


def extract_bpom(text: str) -> str:
    m = _BPOM.search(text or "")
    if not m:
        return ""
    return f"{m.group(1)}{_fix_digits(m.group(2))}{m.group(3) or ''}".upper()


def extract_strengths(text: str) -> list[str]:
    out: list[str] = []
    for m in _STRENGTH.finditer(text or ""):
        val = f"{m.group(1).replace(',', '.')} {m.group(2).lower()}"
        if m.group(4):
            val += f"/{m.group(3) or ''}{m.group(4).lower()}"
        if val not in out:
            out.append(val)
    return out


def extract_dosage_form(text: str) -> str:
    low = normalize_text(text)
    for f in _FORMS:
        if re.search(rf"\b{f}\b", low):
            return normalize_dosage_form(f)
    return ""


def extract_expiry_text(text: str) -> str:
    for line in (text or "").splitlines():
        m = _EXPIRY_LINE.search(line)
        if m and parse_expiry(m.group(0)):
            return m.group(0).strip()
    return ""


def parse_label_text(raw: str) -> ParsedLabel:
    """Turn raw OCR text into candidate structured fields. Never guesses: missing stays empty."""
    text = "\n".join(sanitize_text(l, 200) for l in (raw or "").splitlines() if l.strip())
    strengths = extract_strengths(text)
    fields = OcrFields(
        bpom_number=extract_bpom(text),
        strength=strengths[0] if strengths else "",
        dosage_form=extract_dosage_form(text),
    )
    batch = _BATCH.search(text)
    parsed = ParsedLabel(fields=fields, expiry_text=extract_expiry_text(text),
                         batch=batch.group(1).upper() if batch else "", raw_text=text)
    if len(strengths) > 1:
        parsed.warnings.append("Beberapa kekuatan terdeteksi: " + ", ".join(strengths) + ". Pilih yang benar.")
    if not text:
        parsed.warnings.append("Teks tidak terbaca. Coba foto yang lebih jelas atau isi manual.")
    return parsed
