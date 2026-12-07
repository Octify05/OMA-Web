"""Model C: correct an OCR-read BPOM registration number (NIE) against the register, or say "not read clearly".

    .venv/Scripts/python training/nie_corrector.py

Data: the NIEs in data/oma/id_bpom_obat_terdaftar.csv that match the format (3 letters, 10 digits, 1 letter,
1 digit), split 70/15/15 by NIE. OCR mistakes are simulated (no labelled photo set exists); the substitution,
drop and double costs are LEARNED from the training split's simulated mistakes. Validation picks the acceptance
threshold and margin; the test split is scored once at the end, in two conditions:
  1. the NIE is in the register (a correct accept is the goal), and
  2. the NIE is NOT in the register (removed from the lookup list): every accept is a wrong accept.
Outputs: training/reports/model_c/metrics.json and corrector.json (learned costs + thresholds).
"""
from __future__ import annotations

import csv
import json
import math
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

ROOT = Path(__file__).resolve().parents[1]
CFG_ALL = json.loads((ROOT / "training" / "config.json").read_text(encoding="utf-8"))
CFG = CFG_ALL["model_c_nie"]
SEED = CFG_ALL["seed"]
OUT = ROOT / "training" / "reports" / "model_c"
PATTERN = re.compile(CFG["pattern"])
NOT_CLEAR = None


def load_nies() -> tuple[list[str], list[str]]:
    with (ROOT / "data" / "oma" / "id_bpom_obat_terdaftar.csv").open(encoding="utf-8") as f:
        nies = sorted({re.sub(r"[^A-Z0-9]", "", r["nie"].upper()) for r in csv.DictReader(f)})
    return [n for n in nies if PATTERN.match(n)], [n for n in nies if not PATTERN.match(n)]


def split(nies: list[str]) -> dict[str, list[str]]:
    items = list(nies)
    random.Random(SEED).shuffle(items)
    a = int(len(items) * CFG_ALL["split"]["train"])
    b = int(len(items) * (CFG_ALL["split"]["train"] + CFG_ALL["split"]["valid"]))
    return {"train": items[:a], "valid": items[a:b], "test": items[b:]}


def noisy(nie: str, rng: random.Random) -> str:
    nz = CFG["noise"]
    s = nie
    ops, weights = zip(*nz["op_weights"].items())
    for _ in range(rng.randint(*nz["edits_per_variant"])):
        op = rng.choices(ops, weights)[0]
        pos = [i for i, ch in enumerate(s) if ch in nz["confusions"]]
        if op == "confuse" and pos:
            i = rng.choice(pos); s = s[:i] + nz["confusions"][s[i]] + s[i + 1:]
        elif op == "drop":
            i = rng.randrange(len(s)); s = s[:i] + s[i + 1:]
        elif op == "double":
            i = rng.randrange(len(s)); s = s[:i] + s[i] + s[i:]
    return s


def queries(nies: list[str], tag: str) -> list[tuple[str, str]]:
    rng = random.Random(f"{CFG['noise']['seed']}-{tag}")
    return [(noisy(n, rng), n) for n in nies for _ in range(CFG["noise"]["variants_per_nie"])]


# ---- learned costs
def learn_costs(pairs: list[tuple[str, str]]) -> dict:
    """Edit operations that turn the OCR string back into the true NIE, counted on training pairs.
    Frequent operations get a low cost; anything never seen costs 1.0."""
    sub, ins, dele = Counter(), Counter(), Counter()
    for read, true in pairs:
        for op in Levenshtein.editops(read, true):
            if op.tag == "replace":
                sub[read[op.src_pos] + true[op.dest_pos]] += 1
            elif op.tag == "insert":   # a character the OCR dropped
                ins[true[op.dest_pos]] += 1
            elif op.tag == "delete":   # an extra character the OCR added
                dele[read[op.src_pos]] += 1
    cost = lambda n: round(1.0 / (1.0 + math.log1p(n)), 4)  # noqa: E731
    return {"substitute": {k: cost(v) for k, v in sub.items()}, "insert": {k: cost(v) for k, v in ins.items()},
            "delete": {k: cost(v) for k, v in dele.items()}, "default": 1.0,
            "counts": {"substitute": dict(sub.most_common(30)), "insert": dict(ins.most_common(15)),
                       "delete": dict(dele.most_common(15))}}


def weighted_distance(a: str, b: str, c: dict) -> float:
    """Levenshtein with learned costs (a = OCR string, b = register NIE)."""
    d = c["default"]
    prev = [0.0]
    for ch in b:
        prev.append(prev[-1] + c["insert"].get(ch, d))
    for ca in a:
        cur = [prev[0] + c["delete"].get(ca, d)]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + c["delete"].get(ca, d),
                           cur[j - 1] + c["insert"].get(cb, d),
                           prev[j - 1] + (0.0 if ca == cb else c["substitute"].get(ca + cb, d))))
        prev = cur
    return prev[-1]


class Corrector:
    def __init__(self, register: list[str], costs: dict, threshold: float = 1.0, margin: float = 0.3):
        self.register, self.set, self.costs = register, set(register), costs
        self.threshold, self.margin = threshold, margin

    def candidates(self, read: str) -> list[tuple[str, float]]:
        read = re.sub(r"[^A-Z0-9]", "", read.upper())
        if read in self.set:
            return [(read, 0.0)]
        near = process.extract(read, self.register, scorer=Levenshtein.distance, limit=CFG["candidates_per_query"])
        return sorted(((n, weighted_distance(read, n, self.costs)) for n, _, _ in near), key=lambda x: x[1])

    def correct(self, read: str, cands=None) -> str | None:
        cands = cands if cands is not None else self.candidates(read)
        if not cands:
            return NOT_CLEAR
        best, cost = cands[0]
        if cost == 0.0:
            return best  # exact register match
        second = cands[1][1] if len(cands) > 1 else math.inf
        return best if cost <= self.threshold and second - cost >= self.margin else NOT_CLEAR


def evaluate(corr: Corrector, qs, cache=None, in_register=True) -> dict:
    right = wrong = unclear = 0
    for i, (read, true) in enumerate(qs):
        cands = cache[i] if cache is not None else None
        out = corr.correct(read, cands)
        if out is NOT_CLEAR:
            unclear += 1
        elif in_register and out == true:
            right += 1
        else:
            wrong += 1
    n = len(qs)
    return {"n": n, "exact_match_rate": round(right / n, 4), "wrong_accept_rate": round(wrong / n, 4),
            "not_clear_rate": round(unclear / n, 4), "wrong_accepts": wrong}


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    nies, odd = load_nies()
    parts = split(nies)
    costs = learn_costs(queries(parts["train"], "train"))
    full = sorted(nies)
    sets = {}
    for sp in ("valid", "test"):
        absent = sorted(set(full) - set(parts[sp]))
        sets[sp] = {"in": queries(parts[sp], sp), "absent_register": absent,
                    "out": queries(parts[sp], sp + "-absent")}
    # candidate lists do not depend on threshold/margin: compute once per query
    def cache(qs, register):
        c = Corrector(register, costs)
        return [c.candidates(r) for r, _ in qs]
    vin = cache(sets["valid"]["in"], full)
    vout = cache(sets["valid"]["out"], sets["valid"]["absent_register"])
    grid = []
    for t in (0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0):
        for m in (0.0, 0.1, 0.2, 0.3, 0.5, 0.8, 1.0):
            ci, co = Corrector(full, costs, t, m), Corrector(sets["valid"]["absent_register"], costs, t, m)
            a, b = evaluate(ci, sets["valid"]["in"], vin), evaluate(co, sets["valid"]["out"], vout, in_register=False)
            combined = (a["wrong_accepts"] + b["wrong_accepts"]) / (a["n"] + b["n"])
            grid.append({"threshold": t, "margin": m, "valid_in_register": a, "valid_not_in_register": b,
                         "valid_wrong_accept_combined": round(combined, 4)})
    ok = [g for g in grid if g["valid_wrong_accept_combined"] <= CFG["target_max_wrong_accept"]]
    pick = max(ok, key=lambda g: (g["valid_in_register"]["exact_match_rate"], g["margin"])) if ok else \
        min(grid, key=lambda g: g["valid_wrong_accept_combined"])
    t, m = pick["threshold"], pick["margin"]

    # TEST: once, at the end
    tin = evaluate(Corrector(full, costs, t, m), sets["test"]["in"])
    tout = evaluate(Corrector(sets["test"]["absent_register"], costs, t, m), sets["test"]["out"], in_register=False)
    def exact_lookup(qs, register, in_register=True):  # the app today: accept only an exact register match
        reg = set(register)
        right = sum(r == n for r, n in qs) if in_register else 0
        wrong = sum(r in reg and not (in_register and r == n) for r, n in qs)
        return {"n": len(qs), "exact_match_rate": round(right / len(qs), 4), "wrong_accept_rate": round(wrong / len(qs), 4),
                "not_clear_rate": round((len(qs) - right - wrong) / len(qs), 4), "wrong_accepts": wrong}
    exact_only = {"in_register": exact_lookup(sets["test"]["in"], full),
                  "not_in_register": exact_lookup(sets["test"]["out"], sets["test"]["absent_register"], False)}
    combined = (tin["wrong_accepts"] + tout["wrong_accepts"]) / (tin["n"] + tout["n"])
    res = {"nies_valid_format": len(nies), "nies_bad_format_excluded": odd,
           "split": {k: len(v) for k, v in parts.items()}, "queries_per_nie": CFG["noise"]["variants_per_nie"],
           "learned_cost_counts": costs["counts"], "chosen": {"threshold": t, "margin": m},
           "selection_rule": f"highest validation exact-match rate with combined wrong-accept <= {CFG['target_max_wrong_accept']}",
           "validation_grid": grid,
           "test_in_register": tin, "test_not_in_register": tout, "test_wrong_accept_combined": round(combined, 4),
           "baseline_exact_lookup_only": exact_only,
           "target_met": combined <= CFG["target_max_wrong_accept"], "seconds": round(time.time() - t0, 1)}
    (OUT / "metrics.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (OUT / "corrector.json").write_text(json.dumps({"threshold": t, "margin": m, "pattern": CFG["pattern"],
                                                    "costs": {k: costs[k] for k in ("substitute", "insert", "delete", "default")}},
                                                   indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("split", "chosen", "test_in_register", "test_not_in_register",
                                          "test_wrong_accept_combined", "baseline_exact_lookup_only", "target_met",
                                          "seconds")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
