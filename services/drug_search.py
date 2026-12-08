"""Read-only medicine lookups used by the UI.

Two sources, same functions and return types:
- MedicineData (services/medicine_data.py): the OMA master database, keyed by BPOM NIE. Used by the app.
- a SQLAlchemy Engine: the legacy Pharmasis corpus (masterdata.drugs), kept for its tests and tooling.
Everything returned is third-party, UNVERIFIED content. Callers (UI) must label it so and must
escape text before rendering. Only SELECTs with bound parameters are issued.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine

from services.medicine_data import STATUS_LABEL, MedicineData, ProductSummary

TABLE = "masterdata.drugs"
SECTIONS = ("uses", "warnings", "before_taking", "dosage", "side_effects", "interactions")
_SUMMARY_COLS = "cast(id as text) as id, name, generic_name, drug_class, source, url"


@dataclass
class DrugSummary:
    id: str
    name: str
    generic_name: str
    drug_class: str
    source: str
    url: str
    nie: str = ""    # BPOM registration number (MedicineData only)
    maker: str = ""  # registrant / manufacturer (MedicineData only)
    reg_status: str = ""  # registration: valid / expired / unknown, worked out at query time; '' = not known (legacy)
    reg_until: str = ""   # registration valid until (YYYY-MM-DD) as in the snapshot; '' when unknown


_REG_STATUS = {label: key for key, label in STATUS_LABEL.items()}  # 'Berlaku' -> 'valid', ...


def make_readonly_engine(url: str) -> Engine:
    """Engine that cannot write: PostgreSQL sessions are forced read-only with a statement timeout."""
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("postgresql"):
        kwargs["connect_args"] = {"connect_timeout": 5,
                                  "options": "-c default_transaction_read_only=on -c statement_timeout=10000"}
    return create_engine(url, **kwargs)


def _like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def clean_query(q: str | None, max_len: int = 80) -> str:
    q = re.sub(r"[\x00-\x1f\x7f]", "", q or "")
    return re.sub(r"\s+", " ", q).strip()[:max_len]


def _row(r) -> DrugSummary:
    return DrugSummary(*(("" if v is None else str(v)) for v in r))


def from_product(p: ProductSummary, source: str = "") -> DrugSummary:
    """BPOM product -> the summary the UI renders: id = NIE, generic name = registered composition, class = golongan."""
    return DrugSummary(id=p.nie, name=p.name, generic_name=p.composition, drug_class=p.golongan, source=source,
                       url="", nie=p.nie, maker=p.pendaftar, reg_status=_REG_STATUS.get(p.status_izin, "unknown"),
                       reg_until=p.masa_berlaku)


def search_drugs(engine: Engine, query: str, limit: int = 25) -> list[DrugSummary]:
    """Name / generic-name search; prefix matches first. Empty or 1-char queries return nothing."""
    q = clean_query(query)
    if len(q) < 2:
        return []
    if isinstance(engine, MedicineData):
        return [from_product(p, engine.source) for p in engine.search(q, limit)]
    sql = text(
        f"select {_SUMMARY_COLS} from {TABLE} "
        "where coalesce(is_deleted, false) = false and name is not null and trim(name) <> '' "
        "and (lower(name) like :any escape '\\' or lower(coalesce(generic_name,'')) like :any escape '\\') "
        "order by case when lower(name) like :pre escape '\\' then 0 else 1 end, length(name), name "
        "limit :lim")
    esc = _like_escape(q.lower())
    with engine.connect() as c:
        rows = c.execute(sql, {"any": f"%{esc}%", "pre": f"{esc}%", "lim": int(limit)}).fetchall()
    return [_row(r) for r in rows]


def get_drug(engine: Engine, drug_id: str) -> dict | None:
    """Record for the Database page. With MedicineData, drug_id is a NIE; unknown -> None (no guess)."""
    if isinstance(engine, MedicineData):
        return engine.record(clean_query(drug_id, 64))
    sql = text(f"select {_SUMMARY_COLS}, {', '.join(SECTIONS)} from {TABLE} "
               "where cast(id as text) = :id and coalesce(is_deleted, false) = false")
    with engine.connect() as c:
        r = c.execute(sql, {"id": clean_query(drug_id, 64)}).mappings().first()
    return {k: ("" if v is None else str(v)) for k, v in r.items()} if r else None


def find_exact_names(engine: Engine, tokens: list[str], per_token: int = 3) -> list[DrugSummary]:
    """Corpus records whose name equals (case-insensitive) one of the OCR tokens. Candidates only."""
    if isinstance(engine, MedicineData):
        return [from_product(p, engine.source) for p in engine.by_exact_names(tokens, per_token)]
    toks = sorted({t.lower() for t in tokens if 3 <= len(t) <= 40})[:40]
    if not toks:
        return []
    sql = text(f"select {_SUMMARY_COLS} from {TABLE} "
               "where coalesce(is_deleted, false) = false and lower(name) in :toks order by name limit :lim"
               ).bindparams(bindparam("toks", expanding=True))
    with engine.connect() as c:
        rows = c.execute(sql, {"toks": toks, "lim": per_token * len(toks)}).fetchall()
    return [_row(r) for r in rows]


def count_drugs(engine: Engine) -> int:
    if isinstance(engine, MedicineData):
        return engine.count()
    with engine.connect() as c:
        return int(c.execute(text(f"select count(*) from {TABLE} where coalesce(is_deleted,false)=false")).scalar())
