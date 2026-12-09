"""Model B follow-up on the VALIDATION split only (the test split is not touched).

The main run's abstention used a softmax over 1,405 SVM margins; every confidence fell below 0.2, so every threshold
in the grid abstained on everything. This script refits the chosen model on the same training data and reports
accuracy / wrong / not-sure rates on validation for a margin-based confidence (top-1 score minus top-2 score).
It is an analysis for a decision, not a test result.

    .venv-train/Scripts/python training/model_b_validation_abstention.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
import ingredient_classifier as ic  # noqa: E402


def main() -> int:
    res = json.loads((ic.OUT / "metrics.json").read_text(encoding="utf-8"))
    chosen = res["chosen_model"]
    raw_to_label, rows_per_label, names = ic.load()
    classes = set(rows_per_label)
    parts = ic.split(list(raw_to_label))
    tx, ty = [], []
    for s in parts["train"]:
        tx.append(s); ty.append(raw_to_label[s])
    for lab, ns in names.items():
        for n in sorted(ns):
            tx.append(n); ty.append(lab)
    train_keys = {ic.key(t) for t in tx}
    if chosen["noise_augmentation"]:
        extra = ic.noisy_set(sorted(set(tx)), dict(zip(tx, ty)), "train-aug", set())
        tx += [t for t, _ in extra]; ty += [lab for _, lab in extra]
    m = ic.TextModel(chosen["model"], chosen["C"]).fit(tx, ty)
    vx, vy = map(list, zip(*ic.noisy_set(parts["valid"], raw_to_label, "valid", train_keys)))
    d = m.clf.decision_function(m.vec.transform(vx))
    order = np.argsort(-d, axis=1)
    top, second = d[np.arange(len(d)), order[:, 0]], d[np.arange(len(d)), order[:, 1]]
    gap = top - second
    preds = m.clf.classes_[order[:, 0]]
    base = ic.score(ic.baseline_predict(vx, classes), vy)
    rows = []
    for t in (0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
        p = [pr if g >= t else ic.NOT_SURE for pr, g in zip(preds, gap)]
        rows.append({"margin_threshold": t, **ic.score(p, vy)})
    out = {"note": "validation split only; margin = top-1 minus top-2 SVM score", "model": chosen,
           "baseline_valid_noisy": base, "softmax_confidence_max_on_valid": float(ic.TextModel.scores(m, vx).max()),
           "rows": rows}
    (ic.OUT / "validation_abstention_margin.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
