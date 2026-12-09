"""Rebuild the medicine database and explanation cards from the OMA-datasets CSVs, then check the counts.

    python scripts/rebuild_data.py                    # CSVs from data/oma/, output to data/oma/rebuilt/
    python scripts/rebuild_data.py --src DIR --out DIR

Writes a NEW SQLite file (oma_master.sqlite), id_kartu_penjelasan_obat.jsonl and _coverage_kartu.csv in --out.
It never touches the app's database (data/oma/oma_master.sqlite). Registration status is NOT stored: the stored
status columns are dropped, and the app works status out at query time from masa_berlaku.
Exit code 1 if a count differs from data/oma_meta/_build_stats.json.

Follows build_oma.py and make_cards.py from OMA-datasets. build_oma.py itself needs raw sources that are not
shipped (ddi-qa-dataset, atcd, SIDER TSVs, Alodokter), so this rebuild starts from its CSV outputs.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.medicine_data import DATA_DIR, YOLO_MAP, MedicineData, _StatusExplainer  # noqa: E402
from services.oma_kb import kb_penjelasan as kb  # noqa: E402

STATS = ROOT / "data" / "oma_meta" / "_build_stats.json"
BUILD_DATE = date(2026, 12, 8)  # the date the build stats were computed for (OMA-datasets README)
TABLES = ["id_bpom_obat_terdaftar", "id_bpom_obat_bahan_aktif", "ref_ingredient_crosswalk", "safety_ddi_pairs_ddinter",
          "safety_side_effects_sider", "ref_indications_sider", "ref_atc_ddd_2026", "id_alodokter_drug_info_flagged"]
STORED_STATUS = "status_izin"  # dropped: worked out at query time
INDEXES = ["CREATE INDEX ix_bpom_nie ON id_bpom_obat_terdaftar(nie)",
           "CREATE INDEX ix_bpom_nama ON id_bpom_obat_terdaftar(nama_produk)",
           "CREATE INDEX ix_ing_nie ON id_bpom_obat_bahan_aktif(nie)",
           "CREATE INDEX ix_ddi_a ON safety_ddi_pairs_ddinter(Drug_A)",
           "CREATE INDEX ix_ddi_b ON safety_ddi_pairs_ddinter(Drug_B)"]


def kb_table() -> pd.DataFrame:
    """id_penjelasan_bahan_aktif from kb_penjelasan.py, as make_cards.py builds it (drafts stay marked as drafts)."""
    return pd.DataFrame([dict(bahan=n, kelas=e["k"], manfaat_singkat=e["s"], untuk_apa=e["u"], cara_kerja=e["c"],
                              reaksi_umum=" | ".join(e["r"]), segera_ke_dokter=" | ".join(e["d"]),
                              hati_hati=" | ".join(e["h"]), tag=" | ".join(e["t"]),
                              status_tinjauan="draf - perlu tinjauan apoteker") for n, e in kb.KB.items()])


def build_db(src: Path, db: Path) -> None:
    part = db.with_name(db.name + ".part")
    part.unlink(missing_ok=True)
    con = sqlite3.connect(part)
    try:
        for t in TABLES:
            df = pd.read_csv(src / f"{t}.csv", low_memory=False)
            df.drop(columns=[STORED_STATUS], errors="ignore").to_sql(t, con, index=False)
            print(f"  {t}: {len(df):,} rows")
        yolo = pd.read_csv(YOLO_MAP).drop(columns=[STORED_STATUS], errors="ignore")
        yolo.to_sql("vision_yolo_class_to_bpom_nie", con, index=False)
        kb_table().to_sql("id_penjelasan_bahan_aktif", con, index=False)
        for sql in INDEXES:
            con.execute(sql)
        con.commit()
    finally:
        con.close()
    part.replace(db)


def make_cards(db: Path, out: Path, today: date) -> dict[str, list[int]]:
    """One card per product valid on `today` + coverage per golongan (make_cards.py logic)."""
    ex = _StatusExplainer(str(db))
    ex.today = today
    rows = ex.db.execute("SELECT nie, golongan FROM id_bpom_obat_terdaftar WHERE substr(masa_berlaku,1,10) >= ? "
                         "ORDER BY rowid", (today.isoformat(),)).fetchall()
    stat: dict[str, list[int]] = {}
    with (out / "id_kartu_penjelasan_obat.jsonl").open("w", encoding="utf-8") as f:
        for nie, gol in rows:
            c = ex.explain(nie)
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
            s = stat.setdefault(gol, [0, 0, 0])
            s[0] += 1; s[1] += c["lengkap"]; s[2] += bool(c["isi"])
    ex.db.close()
    pd.DataFrame([dict(golongan=g, produk_berlaku=n, kartu_lengkap=k, persen_lengkap=round(100 * k / n, 1),
                       persen_min_1_bahan=round(100 * p / n, 1)) for g, (n, k, p) in stat.items()]
                 ).to_csv(out / "_coverage_kartu.csv", index=False)
    return stat


def verify(db: Path, kb_csv: Path) -> list[str]:
    """Differences against _build_stats.json (empty = all counts match)."""
    want = json.loads(STATS.read_text(encoding="utf-8"))
    con = sqlite3.connect(db)
    one = lambda sql, p=(): con.execute(sql, p).fetchone()[0]  # noqa: E731
    total = one("SELECT count(*) FROM id_bpom_obat_bahan_aktif")
    got = {
        "bpom_unique_nie": one("SELECT count(DISTINCT nie) FROM id_bpom_obat_terdaftar"),
        "bpom_berlaku": one("SELECT count(*) FROM id_bpom_obat_terdaftar WHERE substr(masa_berlaku,1,10) >= ?",
                            (BUILD_DATE.isoformat(),)),
        "bpom_by_golongan": dict(con.execute("SELECT golongan, count(*) FROM id_bpom_obat_terdaftar GROUP BY 1")),
        "bpom_no_komposisi": one("SELECT count(*) FROM id_bpom_obat_terdaftar WHERE komposisi IS NULL OR trim(komposisi)=''"),
        "ingredient_rows": total,
        "ingredient_rx_mapped_pct": round(100 * one("SELECT count(rxnorm_rxcui) FROM id_bpom_obat_bahan_aktif") / total, 1),
        "ingredient_atc_mapped_pct": round(100 * one("SELECT count(atc_code) FROM id_bpom_obat_bahan_aktif") / total, 1),
        "ingredient_ddinter_mapped_pct": round(100 * one("SELECT count(ddinter_id) FROM id_bpom_obat_bahan_aktif") / total, 1),
        "distinct_ingredients": one("SELECT count(DISTINCT bahan_aktif_norm) FROM id_bpom_obat_bahan_aktif"),
        "ddi_unique_pairs": one("SELECT count(*) FROM safety_ddi_pairs_ddinter"),
        "ddi_by_level": dict(con.execute("SELECT Level, count(*) FROM safety_ddi_pairs_ddinter GROUP BY 1")),
    }
    con.close()
    problems = [f"{k}: expected {want[k]}, got {got[k]}" for k in got if got[k] != want.get(k)]
    problems += [f"{k}: in the stats file but not checked" for k in want if k not in got and k != "bpom_rows_raw"]
    if kb_csv.is_file() and not kb_table().equals(pd.read_csv(kb_csv).fillna("")):
        problems.append(f"id_penjelasan_bahan_aktif from kb_penjelasan.py differs from {kb_csv.name}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, default=DATA_DIR, help="folder with the OMA-datasets CSVs")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "rebuilt", help="output folder (never the app's data/oma)")
    ap.add_argument("--today", type=date.fromisoformat, default=date.today(), help="date for the card set (YYYY-MM-DD)")
    a = ap.parse_args()
    out = a.out.resolve()
    if out == DATA_DIR.resolve():
        print("Refusing to write into data/oma: that would replace the app's database. Use another --out.", file=sys.stderr)
        return 2
    missing = [t for t in TABLES if not (a.src / f"{t}.csv").is_file()]
    if missing:
        print(f"Missing CSVs in {a.src}: {', '.join(missing)}. Copy them from the OMA-datasets package.", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    db = out / "oma_master.sqlite"
    print(f"Building {db}")
    build_db(a.src, db)
    print(f"Making cards for products valid on {a.today}")
    stat = make_cards(db, out, a.today)
    for g, (n, k, _) in sorted(stat.items()):
        print(f"  {g}: {k}/{n} complete ({100 * k / n:.1f}%)")
    MedicineData(db).count()  # the app can open it
    problems = verify(db, a.src / "id_penjelasan_bahan_aktif.csv")
    for p in problems:
        print(f"COUNT CHECK FAILED: {p}", file=sys.stderr)
    print("All counts match _build_stats.json." if not problems else f"{len(problems)} count check(s) failed.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
