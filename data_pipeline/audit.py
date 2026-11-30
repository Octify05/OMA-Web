"""Phase 1 audit CLI. Read-only. Produces data/processed/AUDIT.md.

  python -m data_pipeline.audit --csv data/raw/*.csv
  python -m data_pipeline.audit --pg postgresql+psycopg://user:pw@host/db
  (or set OMA_SOURCE_DATABASE_URL; avoid putting passwords in shell history)
"""
from __future__ import annotations

import argparse
from pathlib import Path

from core.config import ROOT, Settings
from data_pipeline.csv_importer import read_csv_any_encoding


def audit_csv(path: Path) -> str:
    df, enc = read_csv_any_encoding(path)
    lines = [f"### {path.name}", f"- encoding: {enc}", f"- rows: {len(df)}", "", "| column | non-empty | distinct | sample |", "|---|---|---|---|"]
    for c in df.columns:
        col = df[c].astype(str).str.strip()
        ne = col[col != ""]
        sample = str(ne.iloc[0])[:40].replace("|", "/") if len(ne) else ""
        lines.append(f"| {c} | {len(ne)} | {ne.nunique()} | {sample} |")
    return "\n".join(lines)


def audit_pg(url: str) -> str:
    from sqlalchemy import create_engine
    from data_pipeline.postgres_importer import inspect_schema
    info = inspect_schema(create_engine(url))
    lines = ["### PostgreSQL schema"]
    for t, d in info.items():
        lines += [f"#### {t} ({d['rows']} rows)", f"- pk: {d['pk']}", f"- fks: {d['fks']}",
                  "- columns: " + ", ".join(f"{n}:{ty}" for n, ty in d["columns"]), ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", nargs="*", default=[])
    ap.add_argument("--pg", default=Settings.load().source_database_url)
    a = ap.parse_args()
    parts = ["# OMA source data audit (auto-generated, read-only)\n"]
    parts += [audit_csv(Path(p)) for p in a.csv]
    if a.pg:
        parts.append(audit_pg(a.pg))
    if len(parts) == 1:
        raise SystemExit("Nothing to audit: pass --csv files and/or --pg URL.")
    out = ROOT / "data/processed/AUDIT.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n\n".join(parts), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
