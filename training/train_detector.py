"""Fine-tune a YOLO26 detector on the medicine-packaging dataset, then score it on the held-out test split.

Run (after training/prepare_dataset.py):
    .venv-train/Scripts/python training/train_detector.py [--model yolo26n.pt] [--epochs 100] [--device 0]

Outputs:
    runs/detect/<name>/            Ultralytics run folder (curves, confusion matrix, weights)
    models/medicine_detector.pt    best weights, for the app
    models/medicine_detector.json  classes, test metrics, dataset attribution
"""
from __future__ import annotations

import argparse
import json
import shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "datasets" / "medicine_detection" / "data.yaml"
MODELS = ROOT / "models"


def metrics_dict(m, names: dict[int, str]) -> dict:
    """Overall and per-class scores from an Ultralytics DetMetrics object."""
    per_class = {names[int(c)]: round(float(v), 4) for c, v in zip(m.box.ap_class_index, m.box.maps[m.box.ap_class_index])}
    return {
        "mAP50": round(float(m.box.map50), 4),
        "mAP50_95": round(float(m.box.map), 4),
        "precision": round(float(m.box.mp), 4),
        "recall": round(float(m.box.mr), 4),
        "per_class_mAP50_95": per_class,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--model", default="yolo26n.pt", help="pretrained base weights (downloaded on first use)")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--device", default="0", help="'0' = first GPU, 'cpu' = no GPU")
    ap.add_argument("--name", default="medicine_yolo26n")
    a = ap.parse_args()
    if not a.data.is_file():
        raise SystemExit(f"{a.data} not found. Run training/prepare_dataset.py first.")

    from ultralytics import YOLO

    model = YOLO(a.model)
    model.train(data=str(a.data), epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, device=a.device,
                workers=2,             # Windows: few dataloader processes, the machine is memory-tight
                patience=25,           # stop early when validation mAP stops improving
                seed=0, deterministic=True,
                project=str(ROOT / "runs" / "detect"), name=a.name, exist_ok=True, plots=True)

    best_path = Path(model.trainer.best)
    best = YOLO(str(best_path))
    val = best.val(data=str(a.data), split="val", imgsz=a.imgsz, device=a.device, plots=False)
    test = best.val(data=str(a.data), split="test", imgsz=a.imgsz, device=a.device,
                    project=str(ROOT / "runs" / "detect"), name=f"{a.name}_test", exist_ok=True)

    MODELS.mkdir(exist_ok=True)
    shutil.copy2(best_path, MODELS / "medicine_detector.pt")
    card = {
        "model": "medicine_detector.pt",
        "base": a.model,
        "trained": date.today().isoformat(),
        "imgsz": a.imgsz,
        "epochs_requested": a.epochs,
        "classes": best.names,
        "validation": metrics_dict(val, best.names),
        "test": metrics_dict(test, best.names),
        "dataset": {
            "name": "Medicine Detection v10 (Roboflow Universe)",
            "url": "https://universe.roboflow.com/innovisionaries-team-bbj4a/medicine-detection-d4vem",
            "license": "CC BY 4.0",
            "note": "Training copies of photos that also appear in valid/test were removed (training/prepare_dataset.py).",
        },
        "limits": "Recognises only these 14 packages. A detection is a candidate the user must confirm, not proof of identity.",
    }
    (MODELS / "medicine_detector.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    print(json.dumps({"validation": card["validation"], "test": card["test"]}, indent=2))
    print(f"weights: {MODELS / 'medicine_detector.pt'}")


if __name__ == "__main__":
    main()
