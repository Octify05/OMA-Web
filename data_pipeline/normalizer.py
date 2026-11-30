from __future__ import annotations

import re
import unicodedata

_SPLIT = re.compile(r"\s*(?:,|;|/|\+|\bdan\b|\band\b)\s*", re.IGNORECASE)


def normalize_column(name: str) -> str:
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def normalize_text(s: str | None) -> str:
    """Lowercase, strip accents/punctuation, collapse whitespace (for matching only)."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.%\s]", " ", s)).strip()


def split_ingredients(s: str | None) -> list[str]:
    """Split a free-text ingredient field into normalized, de-duplicated names (order kept)."""
    if not s:
        return []
    out: list[str] = []
    for part in _SPLIT.split(str(s)):
        # drop trailing strength like "500 mg" so ingredient identity is name-only
        part = re.sub(r"\b\d+([.,]\d+)?\s*(mg|mcg|µg|g|ml|iu|%)\b", "", part, flags=re.I)
        n = normalize_text(part)
        if n and n not in out:
            out.append(n)
    return out


def normalize_strength(s: str | None) -> str:
    """'500 MG' -> '500mg'; 'sirup 120mg/5ml' -> '120mg/5ml'."""
    if not s:
        return ""
    t = str(s).lower().replace(",", ".")
    t = re.sub(r"\s+", "", t)
    return t.replace("µg", "mcg")


_FORM_ALIASES = {
    "tab": "tablet", "tablet": "tablet", "tablet salut selaput": "tablet",
    "kaplet": "kaplet", "kapl": "kaplet", "caplet": "kaplet",
    "kap": "kapsul", "kapsul": "kapsul", "capsule": "kapsul", "cap": "kapsul",
    "sirup": "sirup", "syrup": "sirup", "sirop": "sirup",
    "drops": "tetes", "tetes": "tetes", "drop": "tetes",
    "krim": "krim", "cream": "krim", "salep": "salep", "ointment": "salep",
    "injeksi": "injeksi", "injection": "injeksi",
    "suspensi": "suspensi", "suspension": "suspensi",
}


def normalize_dosage_form(s: str | None) -> str:
    n = normalize_text(s)
    return _FORM_ALIASES.get(n, n)
