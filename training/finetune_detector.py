"""Model A: fine-tune the app's package detector, compare it with the current model on the TEST split, and replace
the app's model only if the replace rule in training/config.json holds.

Run (after training/prepare_dataset.py):
    .venv-train/Scripts/python training/finetune_detector.py

Outputs in training/reports/model_a/: metrics.json, training curves, confusion matrix, 10 example mistakes.
The baseline weights are kept in models/baseline/ before anything else happens.
"""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "training" / "config.json").read_text(encoding="utf-8"))["model_a_detector"]
DATA = ROOT / CFG["data"]
BASELINE = ROOT / CFG["baseline"]
KEEP = ROOT / "models" / "baseline" / "medicine_detector_v1.pt"
OUT = ROOT / "training" / "reports" / "model_a"
RUNS = ROOT / "runs" / "detect"
NAME = "medicine_yolo26n_ft"


def metrics(m, names) -> dict:
    idx = [int(c) for c in m.box.ap_class_index]
    return {"mAP50": round(float(m.box.map50), 4), "mAP50_95": round(float(m.box.map), 4),
            "precision": round(float(m.box.mp), 4), "recall": round(float(m.box.mr), 4),
            "per_class": {names[c]: {"precision": round(float(p), 4), "recall": round(float(r), 4),
                                     "mAP50": round(float(a50), 4), "mAP50_95": round(float(a), 4)}
                          for c, p, r, a50, a in zip(idx, m.box.p, m.box.r, m.box.ap50, m.box.ap)}}


def replace_decision(base: dict, cand: dict, rule: dict) -> tuple[bool, list[str]]:
    reasons = []
    gain = cand["mAP50_95"] - base["mAP50_95"]
    if gain < rule["min_gain_mAP50_95"]:
        reasons.append(f"mAP50-95 gain {gain:+.4f} < required {rule['min_gain_mAP50_95']}")
    if rule["mAP50_not_lower"] and cand["mAP50"] < base["mAP50"]:
        reasons.append(f"mAP50 lower ({cand['mAP50']} < {base['mAP50']})")
    drops = {c: round(base["per_class"][c]["mAP50_95"] - v["mAP50_95"], 4) for c, v in cand["per_class"].items()
             if c in base["per_class"] and base["per_class"][c]["mAP50_95"] - v["mAP50_95"] > rule["max_class_drop_mAP50_95"]}
    if drops:
        reasons.append(f"classes dropped more than {rule['max_class_drop_mAP50_95']}: {drops}")
    return not reasons, reasons


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def mistakes(model, n: int, conf: float) -> list[dict]:
    """Test images where the app-threshold prediction misses, mislabels or adds a box (IoU >= 0.5 matching)."""
    from PIL import Image, ImageDraw
    test_dir = DATA.parent / "test"
    found = []
    for img in sorted((test_dir / "images").iterdir()):
        w, h = Image.open(img).size
        gt = []
        for line in (test_dir / "labels" / (img.stem + ".txt")).read_text(encoding="utf-8").split("\n"):
            if line.split():
                c, x, y, bw, bh = map(float, line.split())
                gt.append((int(c), ((x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h)))
        r = model.predict(str(img), conf=conf, verbose=False)[0]
        pred = [(int(c), tuple(map(float, b)), float(s)) for c, b, s in zip(r.boxes.cls, r.boxes.xyxy, r.boxes.conf)]
        kinds = []
        used = set()
        for gc, gb in gt:
            best = max(((iou(gb, pb), i) for i, (pc, pb, _) in enumerate(pred)), default=(0, None))
            if best[0] < 0.5:
                kinds.append(f"missed {model.names[gc]}")
            else:
                used.add(best[1])
                if pred[best[1]][0] != gc:
                    kinds.append(f"{model.names[gc]} read as {model.names[pred[best[1]][0]]}")
        kinds += [f"extra box {model.names[pc]} ({s:.2f})" for i, (pc, pb, s) in enumerate(pred) if i not in used]
        if kinds:
            im = Image.open(img).convert("RGB"); d = ImageDraw.Draw(im)
            for gc, gb in gt:
                d.rectangle(gb, outline=(0, 200, 0), width=4); d.text((gb[0] + 4, gb[1] + 4), f"true: {model.names[gc]}", fill=(0, 200, 0))
            for pc, pb, s in pred:
                d.rectangle(pb, outline=(230, 0, 0), width=3); d.text((pb[0] + 4, pb[3] - 14), f"pred: {model.names[pc]} {s:.2f}", fill=(230, 0, 0))
            found.append({"image": img.name, "mistakes": kinds, "picture": im})
    out = []
    (OUT / "mistakes").mkdir(parents=True, exist_ok=True)
    for i, m in enumerate(found[:n], 1):
        p = OUT / "mistakes" / f"{i:02d}_{Path(m['image']).stem[:40]}.jpg"
        m["picture"].thumbnail((900, 900)); m["picture"].save(p, quality=85)
        out.append({"image": m["image"], "mistakes": m["mistakes"], "picture": p.relative_to(ROOT).as_posix()})
    return out, len(found)


def main() -> None:
    import argparse
    from ultralytics import YOLO
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-only", action="store_true",
                    help="skip training and evaluate the existing runs/detect/medicine_yolo26n_ft/weights/best.pt")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    KEEP.parent.mkdir(parents=True, exist_ok=True)
    if not KEEP.is_file():
        shutil.copy2(BASELINE, KEEP)
    t = CFG["train"]
    cand_path = RUNS / NAME / "weights" / "best.pt"
    if not a.eval_only:
        model = YOLO(str(KEEP))
        model.train(data=str(DATA), epochs=t["epochs"], patience=t["patience"], imgsz=t["imgsz"], batch=t["batch"],
                    optimizer=t["optimizer"], lr0=t["lr0"], cos_lr=t["cos_lr"], workers=t["workers"], seed=t["seed"],
                    deterministic=True, device="0", project=str(RUNS), name=NAME, exist_ok=True, plots=True,
                    val=True)
        cand_path = Path(model.trainer.best)
        del model
    import torch
    torch.cuda.empty_cache()
    base, cand = YOLO(str(KEEP)), YOLO(str(cand_path))
    vb = 8  # small evaluation batch: the trainer's own final validation ran out of GPU memory on this laptop
    res = {"date": date.today().isoformat(), "config": CFG, "train_images": len(list((DATA.parent / "train" / "images").iterdir()))}
    for label, m in (("baseline", base), ("candidate", cand)):
        res[f"{label}_valid"] = metrics(m.val(data=str(DATA), split="val", imgsz=t["imgsz"], batch=vb, device="0",
                                              plots=False), m.names)
    # the test split is touched once per model, here, after training and model selection are finished
    for label, m in (("baseline", base), ("candidate", cand)):
        res[f"{label}_test"] = metrics(m.val(data=str(DATA), split="test", imgsz=t["imgsz"], batch=vb, device="0",
                                             project=str(RUNS), name=f"{NAME}_{label}_test", exist_ok=True, plots=True),
                                       m.names)
    replace, reasons = replace_decision(res["baseline_test"], res["candidate_test"], CFG["replace_rule"])
    res["replaced"], res["kept_reasons"] = replace, reasons
    kept = cand if replace else base
    res["mistakes"], res["test_images_with_a_mistake"] = mistakes(kept, CFG["example_mistakes"], CFG["app_confidence"])
    res["mistakes_model"] = "candidate" if replace else "baseline"
    for src, dst in ((RUNS / NAME / "results.png", "training_curves.png"),
                     (RUNS / f"{NAME}_candidate_test" / "confusion_matrix_normalized.png", "confusion_matrix_candidate_test.png"),
                     (RUNS / f"{NAME}_baseline_test" / "confusion_matrix_normalized.png", "confusion_matrix_baseline_test.png")):
        if src.is_file():
            shutil.copy2(src, OUT / dst)
    if replace:
        shutil.copy2(cand_path, BASELINE)
        card = json.loads((ROOT / "models" / "medicine_detector.json").read_text(encoding="utf-8"))
        card.update({"base": "models/baseline/medicine_detector_v1.pt (fine-tuned)", "trained": res["date"],
                     "validation": res["candidate_valid"], "test": res["candidate_test"]})
        (ROOT / "models" / "medicine_detector.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    (OUT / "metrics.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("replaced", "kept_reasons", "test_images_with_a_mistake")}, indent=2))
    for label in ("baseline", "candidate"):
        r = res[f"{label}_test"]
        print(f"{label:9s} test  mAP50 {r['mAP50']:.4f}  mAP50-95 {r['mAP50_95']:.4f}  P {r['precision']:.4f}  R {r['recall']:.4f}")


if __name__ == "__main__":
    main()
