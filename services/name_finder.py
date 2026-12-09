"""Find a candidate medicine name in OCR output when the package detector does not recognise the package.

Two sources, both only candidates for the user to check:
1. a brand OMA knows (the detector's brands) written in the label text, tolerating small OCR errors;
2. the largest text on the label, which on most packaging is the product name.
"""
from __future__ import annotations

import re
from statistics import median

from rapidfuzz import fuzz

from data_pipeline.normalizer import normalize_text
from services.ocr_service import OcrLine

_FUZZY_MIN = 85          # 'panador' vs 'panadol' = 85.7; unrelated words score far lower
_MIN_FUZZY_LEN = 5       # short brands ('inza') must match exactly
_LARGE_FACTOR = 1.6      # largest text must stand out from the median text height
_TRADEMARK = re.compile(r"(?<=[a-z])(TM|™|®|©)|[™®©\"'`]")


def _brand_word(brand: str) -> tuple[str, str]:
    """(word to look for, name to show). The first word of 4+ letters identifies the brand family:
    'Panadol Extra' -> ('panadol', 'Panadol'); 'Neo Rheumacyl' -> ('rheumacyl', 'Neo Rheumacyl'), since 'neo' alone
    would match unrelated labels."""
    words = normalize_text(brand).split()
    for i, w in enumerate(words):
        if len(w) >= 4:
            return w, (brand.split()[0] if i == 0 else brand)
    return words[0], brand


def brand_in_text(raw_text: str, brands: list[str]) -> str:
    """Known brand written in the text. Full names first ('Panadol Extra'), then the brand word ('Panadol'),
    then a near miss of the brand word ('Panador'). Returns '' when nothing matches."""
    words = normalize_text(raw_text).split()
    if not words:
        return ""
    padded = f" {' '.join(words)} "
    for b in sorted(brands, key=len, reverse=True):
        nb = normalize_text(b)
        if nb and f" {nb} " in padded:
            return b
    brand_words = dict(_brand_word(b) for b in brands if normalize_text(b))
    for w in words:
        if w in brand_words:
            return brand_words[w]
    best, best_score = "", 0.0
    for w in words:
        if len(w) < _MIN_FUZZY_LEN:
            continue
        for bw, shown in brand_words.items():
            if len(bw) < _MIN_FUZZY_LEN or w[0] != bw[0]:
                continue
            score = fuzz.ratio(w, bw)
            if score >= _FUZZY_MIN and score > best_score:
                best, best_score = shown, score
    return best


def _clean(text: str) -> str:
    t = _TRADEMARK.sub("", text)
    t = re.sub(r"[^A-Za-z\- ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def largest_text_name(lines: list[OcrLine], min_conf: float = 0.35) -> str:
    """Text of the tallest OCR boxes, if they stand out (>= 1.6x the median height). Up to 3 boxes of near-max
    height are joined in reading order ('Coldcough' + 'Syrup'); repeated words are dropped."""
    boxed = [l for l in lines if l.box and l.height > 0]
    if len(boxed) < 3:
        return ""
    tallest = max(l.height for l in boxed)
    if tallest < _LARGE_FACTOR * median(l.height for l in boxed):
        return ""
    big = sorted((l for l in boxed if l.height >= 0.8 * tallest and l.confidence >= min_conf),
                 key=lambda l: (l.box[1], l.box[0]))[:3]
    words: list[str] = []
    for l in big:
        for w in _clean(l.text).split():
            if len(w) >= 2 and w.lower() not in (x.lower() for x in words):
                words.append(w)
    name = " ".join(words)
    return name if sum(c.isalpha() for c in name) >= 4 else ""
