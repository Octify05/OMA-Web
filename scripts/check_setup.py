"""Setup check for a fresh clone: python scripts/check_setup.py

Fails with a clear message if the medicine data package is missing. The data is not in git (see README,
"Medicine data layer").
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "data" / "oma" / "oma_master.sqlite.zip"
MEMBER = "oma_master.sqlite"


def check(zip_path: Path = ZIP_PATH) -> list[str]:
    """Problems found; empty means the setup is complete."""
    rel = zip_path.relative_to(ROOT) if zip_path.is_relative_to(ROOT) else zip_path
    if not zip_path.is_file():
        return [f"Missing {rel.as_posix()}. Copy oma_master.sqlite.zip from the OMA-datasets package into "
                f"data/oma/. It is not in git because of its size. The Medicine Database and the scan's "
                f"Possible matches stay unavailable without it."]
    try:
        with zipfile.ZipFile(zip_path) as z:
            if MEMBER not in z.namelist():
                return [f"{rel.as_posix()} does not contain {MEMBER}. Use the zip from the OMA-datasets package."]
    except zipfile.BadZipFile:
        return [f"{rel.as_posix()} is not a valid zip file. Copy it again from the OMA-datasets package."]
    return []


def main() -> int:
    problems = check()
    for p in problems:
        print(f"SETUP CHECK FAILED: {p}", file=sys.stderr)
    if not problems:
        print("Setup check passed: medicine data package found.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
