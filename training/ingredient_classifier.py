"""Model B: predict the canonical ingredient (bahan_aktif_norm, 1,405 classes) from raw ingredient text.

    .venv-train/Scripts/python training/ingredient_classifier.py

Data: data/oma/id_bpom_obat_bahan_aktif.csv (raw text -> canonical name) and data/oma/ref_ingredient_crosswalk.csv
(names per class). Baseline: norm_ingredient() from build_oma.py (training/rule_normalizer.py), which produced the
labels, so it is 100% on clean text by construction. The main test is OCR-like noisy text: the SAME noisy strings
(fixed seed, settings fixed in training/config.json) go to the baseline and to the model.

Split by distinct raw string (case and spacing ignored), 70/15/15. Every class's canonical name and crosswalk
synonyms are always in TRAINING. Validation picks the model, its C and the abstention threshold; the test split is
scored once at the end. Outputs: training/reports/model_b/metrics.json and results.md.
"""
from __future__ import annotations

import csv
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))
from rule_normalizer import norm_ingredient  # noqa: E402

CFG_ALL = json.loads((ROOT / "training" / "config.json").read_text(encoding="utf-8"))
CFG = CFG_ALL["model_b_ingredients"]
SEED = CFG_ALL["seed"]
DATA = ROOT / "data" / "oma"
OUT = ROOT / "training" / "reports" / "model_b"
NOT_SURE = None


def key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().casefold())


# ---- data
def load() -> tuple[dict[str, str], Counter, dict[str, set[str]]]:
    raw_to_label: dict[str, str] = {}
    rows_per_label: Counter = Counter()
    with (DATA / "id_bpom_obat_bahan_aktif.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            raw_to_label.setdefault(key(r["bahan_aktif_asli"]), r["bahan_aktif_norm"])
            rows_per_label[r["bahan_aktif_norm"]] += 1
    names: dict[str, set[str]] = defaultdict(set)
    for lab in rows_per_label:
        names[lab].add(key(lab))
    with (DATA / "ref_ingredient_crosswalk.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for col in ("nama_internasional_usan", "rxnorm_name"):
                if r.get(col):
                    names[r["bahan_aktif_norm"]].add(key(r[col]))
    return raw_to_label, rows_per_label, names


def split(raws: list[str]) -> dict[str, list[str]]:
    rng = random.Random(SEED)
    items = sorted(raws)
    rng.shuffle(items)
    n = len(items)
    a, b = int(n * CFG_ALL["split"]["train"]), int(n * (CFG_ALL["split"]["train"] + CFG_ALL["split"]["valid"]))
    return {"train": items[:a], "valid": items[a:b], "test": items[b:]}


# ---- OCR-like noise (fixed settings, fixed seed)
def noisy(text: str, rng: random.Random) -> str:
    nz = CFG["noise"]
    s = text.upper()
    ops, weights = zip(*nz["op_weights"].items())
    for _ in range(rng.randint(*nz["edits_per_variant"])):
        op = rng.choices(ops, weights)[0]
        pos = [i for i, ch in enumerate(s) if ch in nz["confusions"]]
        if op == "confuse" and pos:
            i = rng.choice(pos); s = s[:i] + nz["confusions"][s[i]] + s[i + 1:]
        elif op == "drop" and len(s) > 3:
            i = rng.randrange(len(s)); s = s[:i] + s[i + 1:]
        elif op == "double":
            i = rng.randrange(len(s)); s = s[:i] + s[i] + s[i:]
        elif op == "space" and len(s) > 1:
            sp = [i for i, ch in enumerate(s) if ch == " "]
            if sp and rng.random() < 0.5:
                i = rng.choice(sp); s = s[:i] + s[i + 1:]
            else:
                i = rng.randrange(1, len(s)); s = s[:i] + " " + s[i:]
        elif op == "strength":
            s += rng.choice(nz["strengths"])
    return s


def noisy_set(strings: list[str], labels: dict[str, str], tag: str, exclude: set[str]) -> list[tuple[str, str]]:
    """k noisy variants per string; a variant equal to a training string is left out (no identical string)."""
    rng = random.Random(f"{CFG['noise']['seed']}-{tag}")
    out, seen = [], set()
    for s in strings:
        for _ in range(CFG["noise"]["variants_per_string"]):
            v = noisy(s, rng)
            if key(v) not in exclude and key(v) not in seen:
                seen.add(key(v)); out.append((v, labels[s]))
    return out


# ---- predictors
def baseline_predict(texts: list[str], classes: set[str]) -> list[str | None]:
    out = []
    for t in texts:
        p = norm_ingredient(t)
        out.append(p if p in classes else NOT_SURE)  # an output that is not a known ingredient = "not sure"
    return out


class TextModel:
    def __init__(self, kind: str, c: float):
        from sklearn.feature_extraction.text import TfidfVectorizer
        tf = CFG["tfidf"]
        self.vec = TfidfVectorizer(analyzer=tf["analyzer"], ngram_range=tuple(tf["ngram_range"]),
                                   lowercase=tf["lowercase"], sublinear_tf=tf["sublinear_tf"], dtype=np.float32)
        self.kind, self.c = kind, c

    def fit(self, texts, labels):
        from sklearn.linear_model import LogisticRegression
        from sklearn.svm import LinearSVC
        x = self.vec.fit_transform(texts)
        self.clf = (LinearSVC(C=self.c, random_state=SEED) if self.kind == "linear_svm"
                    else LogisticRegression(C=self.c, max_iter=2000, random_state=SEED))
        self.clf.fit(x, labels)
        return self

    def scores(self, texts) -> np.ndarray:
        """Class probabilities (logreg) or softmax of the SVM margins (a confidence score, not calibrated)."""
        x = self.vec.transform(texts)
        if self.kind == "linear_svm":
            d = self.clf.decision_function(x)
            e = np.exp(d - d.max(axis=1, keepdims=True))
            return e / e.sum(axis=1, keepdims=True)
        return self.clf.predict_proba(x)

    def predict(self, texts, threshold: float = 0.0, k: int = 3):
        s = self.scores(texts)
        top = np.argsort(-s, axis=1)[:, :k]
        cls = self.clf.classes_
        preds = [cls[t[0]] if s[i, t[0]] >= threshold else NOT_SURE for i, t in enumerate(top)]
        return preds, [[cls[j] for j in t] for t in top], s.max(axis=1)


# ---- metrics
def score(preds, gold) -> dict:
    n = len(gold)
    right = sum(p == g for p, g in zip(preds, gold))
    unsure = sum(p is NOT_SURE for p in preds)
    wrong = n - right - unsure
    return {"n": n, "top1_accuracy": round(right / n, 4), "wrong_rate": round(wrong / n, 4),
            "not_sure_rate": round(unsure / n, 4),
            "accuracy_when_answering": round(right / (n - unsure), 4) if n > unsure else None}


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    raw_to_label, rows_per_label, names = load()
    classes = set(rows_per_label)
    parts = split(list(raw_to_label))
    train_texts, train_labels = [], []
    for s in parts["train"]:
        train_texts.append(s); train_labels.append(raw_to_label[s])
    for lab, ns in names.items():  # every class is known by name in training
        for n in sorted(ns):
            train_texts.append(n); train_labels.append(lab)
    train_keys = {key(t) for t in train_texts}
    seen_raw = {raw_to_label[s] for s in parts["train"]}

    sets = {}
    for sp in ("valid", "test"):
        clean = [s for s in parts[sp] if s not in train_keys]
        sets[f"{sp}_clean"] = [(s, raw_to_label[s]) for s in clean]
        sets[f"{sp}_noisy"] = noisy_set(parts[sp], raw_to_label, sp, train_keys)
    sizes = {"distinct_raw_strings": len(raw_to_label), "classes": len(classes),
             **{f"{k}_raw_strings": len(v) for k, v in parts.items()},
             "train_examples_with_names": len(train_texts),
             **{k: len(v) for k, v in sets.items()},
             "dropped_from_clean_eval_identical_to_a_training_name": {
                 sp: len(parts[sp]) - len(sets[f"{sp}_clean"]) for sp in ("valid", "test")}}
    print(json.dumps(sizes, indent=2))

    # model selection on VALIDATION (noisy), no abstention
    vx, vy = zip(*sets["valid_noisy"])
    search = []
    extra = noisy_set(sorted(set(train_texts)), dict(zip(train_texts, train_labels)), "train-aug", set())
    for cand in CFG["candidates"]:
        for aug in cand["noise_augmentation"]:
            tx, ty = list(train_texts), list(train_labels)
            if aug:  # noisy copies of the TRAINING strings only, from their own seed stream
                tx += [t for t, _ in extra]; ty += [lab for _, lab in extra]
            for c in cand["C"]:
                t1 = time.time()
                m = TextModel(cand["model"], c).fit(tx, ty)
                p, _, _ = m.predict(list(vx))
                r = {"model": cand["model"], "C": c, "noise_augmentation": aug, **score(p, vy),
                     "fit_seconds": round(time.time() - t1, 1)}
                search.append((r, m)); print(r)
    best_r, best = max(search, key=lambda rm: (rm[0]["top1_accuracy"], -rm[0]["fit_seconds"]))
    base_valid = score(baseline_predict(list(vx), classes), vy)

    # abstention threshold on VALIDATION: highest accuracy whose wrong-answer rate is not above the baseline's
    _, _, conf = best.predict(list(vx))
    thr_rows = []
    for t in CFG["abstention_thresholds"]:
        p, _, _ = best.predict(list(vx), threshold=t)
        thr_rows.append({"threshold": t, **score(p, vy)})
    ok = [r for r in thr_rows if r["wrong_rate"] <= base_valid["wrong_rate"]]
    chosen = max(ok, key=lambda r: r["top1_accuracy"])["threshold"] if ok else max(CFG["abstention_thresholds"])

    # TEST: once, at the end
    res = {"sizes": sizes, "selection_on_valid": [r for r, _ in search], "chosen_model": best_r,
           "baseline_valid_noisy": base_valid, "valid_thresholds": thr_rows, "chosen_threshold": chosen,
           "threshold_rule": "highest validation accuracy whose wrong-answer rate is not above the baseline's"}
    for name in ("test_noisy", "test_clean"):
        if not sets[name]:
            continue
        x, y = map(list, zip(*sets[name]))
        p0, top3, _ = best.predict(x)
        pt, _, _ = best.predict(x, threshold=chosen)
        res[name] = {
            "baseline": score(baseline_predict(x, classes), y),
            "model_no_abstention": {**score(p0, y), "top3_accuracy": round(sum(g in t for g, t in zip(y, top3)) / len(y), 4)},
            "model_with_abstention": score(pt, y),
            "thresholds": [{"threshold": t, **score(best.predict(x, threshold=t)[0], y)} for t in CFG["abstention_thresholds"]],
        }
        only_name = [i for i, g in enumerate(y) if g not in seen_raw]
        if only_name:
            res[name]["classes_seen_only_by_name"] = {
                "n": len(only_name),
                "baseline": score([baseline_predict(x, classes)[i] for i in only_name], [y[i] for i in only_name]),
                "model_with_abstention": score([pt[i] for i in only_name], [y[i] for i in only_name])}
        if name == "test_noisy":
            rare = sorted({g for g in y}, key=lambda g: (rows_per_label[g], g))[:15]
            res["rarest_classes_test_noisy"] = [
                {"class": g, "rows_in_data": rows_per_label[g],
                 "examples": sum(1 for v in y if v == g),
                 "model_errors": [{"input": x[i], "answer": pt[i]} for i in range(len(y)) if y[i] == g and pt[i] not in (g, NOT_SURE)],
                 "model_not_sure": sum(1 for i in range(len(y)) if y[i] == g and pt[i] is NOT_SURE),
                 "baseline_right": sum(1 for i in range(len(y)) if y[i] == g and baseline_predict([x[i]], classes)[0] == g)}
                for g in rare]
    tn = res["test_noisy"]
    res["target_met"] = tn["model_with_abstention"]["top1_accuracy"] >= tn["baseline"]["top1_accuracy"]
    res["seconds"] = round(time.time() - t0, 1)
    (OUT / "metrics.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("chosen_model", "chosen_threshold", "target_met")}, indent=2))
    for name in ("test_noisy", "test_clean"):
        if name in res:
            print(name, {k: res[name][k] for k in ("baseline", "model_no_abstention", "model_with_abstention")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
