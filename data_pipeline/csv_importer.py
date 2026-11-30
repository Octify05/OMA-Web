from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from sqlalchemy.engine import Engine

from core.exceptions import ImportErrorOMA
from data_pipeline.normalizer import normalize_column, split_ingredients
from database.connection import session_scope
from database.models import ImportLog, Medicine

_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")

# OMA field -> source column (normalized name). MUST be supplied after the Phase 1 audit;
# we never guess a schema. Required: brand_name.
ColumnMap = dict[str, str]


def read_csv_any_encoding(path: Path) -> tuple[pd.DataFrame, str]:
    last: Exception | None = None
    for enc in _ENCODINGS:
        try:
            df = pd.read_csv(path, dtype=str, encoding=enc, keep_default_na=False)
            df.columns = [normalize_column(c) for c in df.columns]
            return df, enc
        except UnicodeDecodeError as e:
            last = e
    raise ImportErrorOMA(f"Cannot decode {path}: {last}")


def import_medicines_csv(engine: Engine, path: Path, mapping: ColumnMap, source_name: str,
                         source_version: str | None = None,
                         id_column: str | None = None) -> dict:
    """Import rows as UNVERIFIED medicines. Read-only on the source file."""
    if "brand_name" not in mapping:
        raise ImportErrorOMA("mapping must include 'brand_name'")
    df, enc = read_csv_any_encoding(path)
    missing = [c for c in mapping.values() if c not in df.columns]
    if missing:
        raise ImportErrorOMA(f"Columns not in file: {missing}. Available: {list(df.columns)}")

    imported, skipped, reasons = 0, 0, []
    with session_scope(engine) as s:
        for i, row in df.iterrows():
            get = lambda f: (row[mapping[f]].strip() or None) if f in mapping else None  # noqa: E731
            brand = get("brand_name")
            if not brand:
                skipped += 1
                reasons.append(f"row {i}: empty brand_name")
                continue
            ing_src = get("active_ingredients") or get("generic_name")
            s.add(Medicine(
                brand_name=brand, generic_name=get("generic_name"),
                active_ingredients=json.dumps(split_ingredients(ing_src)),
                strength=get("strength"), dosage_form=get("dosage_form"),
                drug_class=get("drug_class"), manufacturer=get("manufacturer"),
                bpom_number=get("bpom_number"),
                source_name=source_name,
                source_record_id=(row[id_column] if id_column else str(i)),
                verification_status="unverified",  # never auto-verified
            ))
            imported += 1
        s.add(ImportLog(source_name=source_name, source_version=source_version,
                        rows_read=len(df), rows_imported=imported, rows_skipped=skipped,
                        notes=f"encoding={enc}\n" + "\n".join(reasons[:200])))
    return {"read": len(df), "imported": imported, "skipped": skipped, "encoding": enc}
