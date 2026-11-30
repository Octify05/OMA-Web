from __future__ import annotations

import re
from dataclasses import dataclass, field

_DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|ml|iu|tablet|kaplet|kapsul|sendok|tetes|kali)\b", re.I)
SECTIONS = ("purpose", "usage_instructions", "warnings", "contraindications", "side_effects", "storage")


@dataclass
class ValidationResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    verification_status: str = "insufficient_evidence"


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s.lower().replace(",", "."))


def validate_explanation(explanation: dict, evidence: dict[str, str]) -> ValidationResult:
    """explanation: output_schema dict. evidence: source_id -> retrieved passage text.
    Rules: every non-empty section cites existing sources; every dose/quantity in the text must
    literally appear in a cited passage; sections without evidence must be empty."""
    problems: list[str] = []
    supported = 0
    for sec in SECTIONS:
        block = explanation.get(sec) or {}
        text, sources = (block.get("explanation") or "").strip(), block.get("sources") or []
        if not text:
            continue
        if not sources:
            problems.append(f"{sec}: tidak ada sumber")
            continue
        unknown = [s for s in sources if s not in evidence]
        if unknown:
            problems.append(f"{sec}: sumber tidak ada: {unknown}")
            continue
        cited = _norm(" ".join(evidence[s] for s in sources))
        for m in _DOSE.findall(text):
            if _norm(m) not in cited:
                problems.append(f"{sec}: angka/dosis tidak didukung bukti: {m!r}")
        if not any(p.startswith(sec) for p in problems):
            supported += 1
    if problems:
        return ValidationResult(False, problems, "insufficient_evidence")
    status = "verified" if supported == len([s for s in SECTIONS]) else (
        "partially_verified" if supported else "insufficient_evidence")
    return ValidationResult(True, [], status)
