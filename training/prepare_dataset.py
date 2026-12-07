"""Copy the Roboflow medicine-packaging dataset into data/datasets/ and remove train/eval leakage.

The source folder is only read, never changed. Roboflow made 3 augmented copies of each training photo;
some source photos also appear in valid/test. Their training copies are left out so that validation and
test scores measure photos the model has never seen.

Run:  .venv-train/Scripts/python training/prepare_dataset.py [--src PATH] [--dst PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC = Path.home() / "Downloads" / "Medicine_Detection.v10i.yolo26"
DEFAULT_DST = ROOT / "data" / "datasets" / "medicine_detection"
SPLITS = ("train", "valid", "test")
IMG_EXT = {".jpg", ".jpeg", ".png"}


def source_photo(name: str) -> str:
    """'20231024_190933_jpg.rf.<hash>.jpg' -> '20231024_190933_jpg' (the photo before augmentation)."""
    return name.split(".rf.")[0] if ".rf." in name else Path(name).stem


def read_names(data_yaml: Path) -> list[str]:
    """Read `names: [...]` from Roboflow's data.yaml without needing PyYAML."""
    m = re.search(r"^names:\s*\[(.*)\]\s*$", data_yaml.read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit(f"Could not find a one-line 'names: [...]' list in {data_yaml}")
    return [n.strip().strip("'\"") for n in m.group(1).split(",")]


def check_label(path: Path, nc: int) -> list[str]:
    """Return problems in one YOLO label file (class id range, 5 columns, coordinates inside 0..1)."""
    problems = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 5:
            problems.append(f"{path.name}:{i}: expected 5 columns, got {len(parts)}")
            continue
        cls, *xywh = parts
        if not cls.isdigit() or int(cls) >= nc:
            problems.append(f"{path.name}:{i}: class id {cls} outside 0..{nc - 1}")
        if any(not 0.0 <= float(v) <= 1.0 for v in xywh):
            problems.append(f"{path.name}:{i}: coordinate outside 0..1")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC)
    ap.add_argument("--dst", type=Path, default=DEFAULT_DST)
    a = ap.parse_args()
    src, dst = a.src.resolve(), a.dst.resolve()
    if not (src / "data.yaml").is_file():
        raise SystemExit(f"No data.yaml in {src}")
    if dst.exists():
        shutil.rmtree(dst)  # dst is our own generated copy under data/datasets/, rebuilt each run

    names = read_names(src / "data.yaml")
    images = {s: sorted(p for p in (src / s / "images").iterdir() if p.suffix.lower() in IMG_EXT) for s in SPLITS}
    eval_photos = {source_photo(p.name) for s in ("valid", "test") for p in images[s]}

    report: dict = {"source": str(src), "classes": names, "splits": {}, "dropped_from_train": [], "problems": []}
    for split in SPLITS:
        (dst / split / "images").mkdir(parents=True)
        (dst / split / "labels").mkdir(parents=True)
        kept = 0
        for img in images[split]:
            if split == "train" and source_photo(img.name) in eval_photos:
                report["dropped_from_train"].append(img.name)
                continue
            label = src / split / "labels" / (img.stem + ".txt")
            if not label.is_file():
                report["problems"].append(f"{split}/{img.name}: no label file")
                continue
            report["problems"] += check_label(label, len(names))
            shutil.copy2(img, dst / split / "images" / img.name)
            shutil.copy2(label, dst / split / "labels" / label.name)
            kept += 1
        report["splits"][split] = {"images": kept, "source_photos": len({source_photo(p.name) for p in images[split]})}

    # Absolute path so Ultralytics resolves the splits no matter where it is started from.
    (dst / "data.yaml").write_text(
        f"path: {dst.as_posix()}\ntrain: train/images\nval: valid/images\ntest: test/images\n\n"
        f"nc: {len(names)}\nnames: {json.dumps(names)}\n", encoding="utf-8")
    for f in ("README.dataset.txt", "README.roboflow.txt"):
        if (src / f).is_file():
            shutil.copy2(src / f, dst / f)  # keeps the CC BY 4.0 attribution with the copy
    (dst / "prepare_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps({k: report[k] for k in ("splits",)}, indent=2))
    print(f"dropped from train (photo also in valid/test): {len(report['dropped_from_train'])} images")
    print(f"label problems: {len(report['problems'])}")
    for p in report["problems"][:20]:
        print("  ", p)
    print(f"written: {dst / 'data.yaml'}")
    if report["problems"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
