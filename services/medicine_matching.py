from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from rapidfuzz import fuzz

from data_pipeline.normalizer import normalize_dosage_form, normalize_strength, normalize_text


class Confidence(str, Enum):
    HIGH = "high"      # still requires user confirmation
    MEDIUM = "medium"  # show several candidates
    LOW = "low"        # ask for clearer image / manual correction


@dataclass
class OcrFields:
    brand_name: str = ""
    active_ingredients: list[str] = field(default_factory=list)
    strength: str = ""
    dosage_form: str = ""
    bpom_number: str = ""


@dataclass
class Candidate:
    medicine_id: int
    score: float  # 0..100
    reasons: list[str]
    conflicts: list[str]


@dataclass
class MatchResult:
    confidence: Confidence
    candidates: list[Candidate]
    requires_confirmation: bool = True  # always: similarity is not proof of identity


def score_candidate(f: OcrFields, rec: dict) -> Candidate:
    """rec keys: medicine_id, brand_name, active_ingredients (list), strength, dosage_form, bpom_number."""
    reasons: list[str] = []
    conflicts: list[str] = []
    name_score = fuzz.WRatio(normalize_text(f.brand_name), normalize_text(rec["brand_name"])) if f.brand_name else 0
    score = name_score * 0.6
    if name_score >= 99:
        reasons.append("nama sama persis")

    if f.active_ingredients and rec.get("active_ingredients"):
        a, b = set(map(normalize_text, f.active_ingredients)), set(map(normalize_text, rec["active_ingredients"]))
        overlap = len(a & b) / max(len(a | b), 1)
        score += overlap * 20
        if overlap == 1:
            reasons.append("zat aktif cocok")
        elif overlap == 0:
            conflicts.append("zat aktif berbeda")

    for label, fa, fb, norm, pts in (
        ("kekuatan", f.strength, rec.get("strength"), normalize_strength, 10),
        ("bentuk sediaan", f.dosage_form, rec.get("dosage_form"), normalize_dosage_form, 5),
    ):
        if fa and fb:
            if norm(fa) == norm(fb):
                score += pts
                reasons.append(f"{label} cocok")
            else:
                conflicts.append(f"{label} berbeda")
    if f.bpom_number and rec.get("bpom_number"):
        if normalize_text(f.bpom_number) == normalize_text(rec["bpom_number"]):
            score += 5
            reasons.append("nomor registrasi cocok dengan data (belum diverifikasi resmi)")
        else:
            conflicts.append("nomor registrasi berbeda")
    return Candidate(rec["medicine_id"], min(score, 100.0), reasons, conflicts)


def match_medicine(f: OcrFields, records: list[dict], top_k: int = 5,
                   high: float = 85, medium: float = 60) -> MatchResult:
    cands = sorted((score_candidate(f, r) for r in records), key=lambda c: c.score, reverse=True)[:top_k]
    if not cands or cands[0].score < medium:
        return MatchResult(Confidence.LOW, cands)
    top = cands[0]
    # A conflict on strength/form/ingredient, or a near-tied runner-up, caps confidence at MEDIUM.
    ambiguous = len(cands) > 1 and cands[1].score >= top.score - 5
    if top.score >= high and not top.conflicts and not ambiguous:
        return MatchResult(Confidence.HIGH, cands)
    return MatchResult(Confidence.MEDIUM, cands)
