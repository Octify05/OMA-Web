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
# Lines about how much to take or how much is in the pack. Their quantities are not the product strength.
_DOSING = re.compile(r"\d\s*(?:to|sampai|s/d|-|–)\s*\d|^\s*(?:to|sampai|s/d)\s+\d|\b(?:teaspoons?|tablespoons?|sendok|takaran|doses?|dosis|"
                     r"every|setiap|times|kali|hours?|jam|years?|tahun|net|netto|neto|contents|isi|fl\.?\s*oz)\b", re.I)
# Composition cues: "Each 5 mL contains:", "Tiap kaplet mengandung", "Komposisi:".
_COMPOSITION = re.compile(r"\b(?:contains?|mengandung|komposisi|composition)\b", re.I)
_PHARMACOPOEIA = re.compile(r"\b(?:USP|BP|NF|Ph\.?\s*Eur)\b\.?", re.I)
_SALTS = {"hydrochloride", "hcl", "maleate", "bitartrate", "sodium", "natrium", "potassium", "kalium", "calcium",
          "kalsium", "citrate", "sulfate", "sulphate", "phosphate", "acetate", "besylate", "besilate", "mesylate",
          "tartrate", "succinate", "fumarate", "bromide", "hydrobromide", "monohydrate", "trihydrate", "anhydrous"}
_ING_LINE = re.compile(r"^(?P<name>[A-Za-z][A-Za-z\-\s]{2,60}?)[\s,.*]*(?:\b(?:USP|BP|NF|Ph\.?\s*Eur)\b)?[\s.,*]*"
                       r"(?P<strength>\d{1,4}(?:[.,]\d{1,3})?[ \t]*(?:mg|mcg|µg|g|ml|iu|%))(?![A-Za-z])", re.I)
_NOT_INGREDIENT = {"each", "tiap", "setiap", "per", "adults", "dewasa", "children", "anak", "take", "minum", "dose",
                   "dosis", "and", "dan", "with", "for", "of", "to", "oral", "administration", "kaplet", "tablet",
                   "kapsul", "sirup", "syrup", "net", "isi"}


@dataclass
class ParsedLabel:
    fields: OcrFields
    expiry_text: str = ""
    batch: str = ""
    raw_text: str = ""
    # Everything extracted from OCR is a candidate; the user must confirm/correct it.
    warnings: list[str] = field(default_factory=list)
    ingredients: list[tuple[str, str]] = field(default_factory=list)  # (name as printed, strength)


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


def extract_ingredients(text: str) -> list[tuple[str, str]]:
    """Active ingredients with their strength, from composition lines such as
    'Chlorpheniramine Maleate, USP ..... 2 mg' or 'Tiap kaplet mengandung Paracetamol 500 mg'.
    A line counts only with evidence that it lists an ingredient: a pharmacopoeia mark (USP/BP), a salt
    name, or a composition cue on the same line or up to 8 lines before. 'Brand 500 mg' alone is not enough."""
    lines = (text or "").splitlines()
    cues = [i for i, l in enumerate(lines) if _COMPOSITION.search(l)]
    out: list[tuple[str, str]] = []
    for i, line in enumerate(lines):
        if _DOSING.search(line):
            continue
        seg = _COMPOSITION.split(line)[-1].split(":")[-1].strip()  # text after "mengandung" / "contains:"
        m = _ING_LINE.match(seg)
        if not m:
            continue
        words = [w for w in re.split(r"[\s\-]+", m.group("name").strip(" ,.*")) if w]
        words = [w for w in words if w.lower() not in _NOT_INGREDIENT and not _PHARMACOPOEIA.fullmatch(w)]
        if not 1 <= len(words) <= 4 or any(len(w) < 3 for w in words):
            continue
        evidence = (_PHARMACOPOEIA.search(seg[:m.start("strength")]) or any(w.lower() in _SALTS for w in words)
                    or any(0 <= i - c <= 8 for c in cues))
        if not evidence:
            continue
        name = " ".join(words)
        strength = re.sub(r"[ \t]+", " ", m.group("strength").replace(",", ".")).lower()
        strength = re.sub(r"(\d)(?=[a-z%])", r"\1 ", strength)
        if (name, strength) not in out:
            out.append((name, strength))
    return out


def parse_label_text(raw: str) -> ParsedLabel:
    """Turn raw OCR text into candidate structured fields. Never guesses: missing stays empty."""
    text = "\n".join(sanitize_text(l, 200) for l in (raw or "").splitlines() if l.strip())
    ingredients = extract_ingredients(text)
    # Quantities on dosing / pack-size lines ("5 to 10 mL", "Net contents 473 mL") are not the product strength.
    strengths = extract_strengths("\n".join(l for l in text.splitlines() if not _DOSING.search(l)))
    if ingredients:
        strength = " + ".join(s for _, s in ingredients)
    else:
        strength = strengths[0] if strengths else ""
    fields = OcrFields(
        active_ingredients=[n for n, _ in ingredients],
        bpom_number=extract_bpom(text),
        strength=strength,
        dosage_form=extract_dosage_form(text),
    )
    batch = _BATCH.search(text)
    parsed = ParsedLabel(fields=fields, expiry_text=extract_expiry_text(text),
                         batch=batch.group(1).upper() if batch else "", raw_text=text, ingredients=ingredients)
    if len(strengths) > 1 and not ingredients:
        parsed.warnings.append("Several strengths found: " + ", ".join(strengths) + ". Check the package to see which one belongs to the medicine.")
    if not text:
        parsed.warnings.append("No text could be read. Try a sharper, well-lit photo.")
    return parsed
