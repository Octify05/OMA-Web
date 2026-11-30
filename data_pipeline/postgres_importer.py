from __future__ import annotations

from pathlib import Path

import pandas as pd
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def inspect_schema(engine: Engine) -> dict:
    """Read-only schema audit: tables, columns, PKs, FKs, row counts."""
    insp = inspect(engine)
    out: dict = {}
    with engine.connect() as c:
        for schema in insp.get_schema_names():
            if schema in ("information_schema", "pg_catalog"):
                continue
            for t in insp.get_table_names(schema=schema):
                name = f"{schema}.{t}"
                count = c.execute(text(f'SELECT count(*) FROM "{schema}"."{t}"')).scalar()
                out[name] = {
                    "rows": count,
                    "columns": [(col["name"], str(col["type"])) for col in insp.get_columns(t, schema=schema)],
                    "pk": insp.get_pk_constraint(t, schema=schema).get("constrained_columns", []),
                    "fks": [(fk["constrained_columns"], fk["referred_table"])
                            for fk in insp.get_foreign_keys(t, schema=schema)],
                }
    return out


def export_table(engine: Engine, schema: str, table: str, out_dir: Path, chunk: int = 20000) -> Path:
    """Copy a table to CSV under data/processed (the source DB is never modified)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{schema}.{table}.csv"
    first = True
    for df in pd.read_sql_query(text(f'SELECT * FROM "{schema}"."{table}"'), engine, chunksize=chunk):
        df.to_csv(path, mode="w" if first else "a", header=first, index=False)
        first = False
    return path
