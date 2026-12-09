"""The app's medicine database against the OMA-datasets build records (data/oma_meta/).

Skipped when the medicine data is not installed (see scripts/check_setup.py).
"""
import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from services.medicine_data import DATA_DIR, YOLO_MAP, MedicineData, normalize_nie

META = Path(__file__).resolve().parents[1] / "data" / "oma_meta"
BUILD_DATE = date(2026, 12, 8)  # OMA-datasets README: "Built 8 Dec 2026"; registration status is relative to it
CARDS = DATA_DIR / "id_kartu_penjelasan_obat.jsonl"


@pytest.fixture(scope="module")
def data():
    try:
        return MedicineData.open_default()
    except Exception:
        pytest.skip("medicine data not available")


@pytest.fixture(scope="module")
def stats():
    return json.loads((META / "_build_stats.json").read_text(encoding="utf-8"))


def q(data, sql, params=()):
    return data.db.execute(sql, params).fetchall()


def test_row_counts_match_build_stats(data, stats):
    assert data.count() == stats["bpom_unique_nie"]
    assert dict(q(data, "SELECT golongan, count(*) FROM id_bpom_obat_terdaftar GROUP BY 1")) == stats["bpom_by_golongan"]
    assert q(data, "SELECT count(*) FROM id_bpom_obat_terdaftar "
                   "WHERE komposisi IS NULL OR trim(komposisi) = ''")[0][0] == stats["bpom_no_komposisi"]
    assert q(data, "SELECT count(*) FROM id_bpom_obat_terdaftar WHERE substr(masa_berlaku,1,10) >= ?",
             (BUILD_DATE.isoformat(),))[0][0] == stats["bpom_berlaku"]
    assert q(data, "SELECT count(*) FROM id_bpom_obat_bahan_aktif")[0][0] == stats["ingredient_rows"]
    assert q(data, "SELECT count(DISTINCT bahan_aktif_norm) FROM id_bpom_obat_bahan_aktif")[0][0] == stats["distinct_ingredients"]
    assert q(data, "SELECT count(*) FROM safety_ddi_pairs_ddinter")[0][0] == stats["ddi_unique_pairs"]
    assert dict(q(data, "SELECT Level, count(*) FROM safety_ddi_pairs_ddinter GROUP BY 1")) == stats["ddi_by_level"]


def unmapped_ingredients(data) -> dict[str, list[str]]:
    """Ingredient names (bahan_aktif_norm) with no RxNorm / ATC / DDInter mapping on any of their rows."""
    out = {}
    for col, key in (("rxnorm_rxcui", "rxnorm"), ("atc_code", "atc"), ("ddinter_id", "ddinter")):
        out[key] = [r[0] for r in q(data, f"SELECT bahan_aktif_norm FROM id_bpom_obat_bahan_aktif GROUP BY 1 "
                                          f"HAVING count({col}) = 0 ORDER BY 1")]
    return out


def test_crosswalk_mapping_rates_match_build_stats_and_unmapped_list_is_consistent(data, stats):
    total = q(data, "SELECT count(*) FROM id_bpom_obat_bahan_aktif")[0][0]
    unmapped = unmapped_ingredients(data)
    for col, key, stat in (("rxnorm_rxcui", "rxnorm", "ingredient_rx_mapped_pct"),
                           ("atc_code", "atc", "ingredient_atc_mapped_pct"),
                           ("ddinter_id", "ddinter", "ingredient_ddinter_mapped_pct")):
        mapped = q(data, f"SELECT count({col}) FROM id_bpom_obat_bahan_aktif")[0][0]
        assert round(100 * mapped / total, 1) == stats[stat], key
        rows_unmapped = q(data, f"SELECT count(*) FROM id_bpom_obat_bahan_aktif WHERE {col} IS NULL")[0][0]
        # every unmapped row belongs to an ingredient on the list (an ingredient is never half-mapped)
        listed_rows = sum(q(data, "SELECT count(*) FROM id_bpom_obat_bahan_aktif WHERE bahan_aktif_norm = ?", (n,))[0][0]
                          for n in unmapped[key])
        assert listed_rows == rows_unmapped == total - mapped, key
    print({k: len(v) for k, v in unmapped.items()})  # full lists: training/data_checks.md


def test_every_live_card_equals_the_stored_card():
    """Regression fixture: explain(nie) built live equals id_kartu_penjelasan_obat.jsonl for all valid products."""
    if not CARDS.is_file():
        pytest.skip("id_kartu_penjelasan_obat.jsonl not installed")
    data = MedicineData.open_default()
    n, diffs = 0, []
    with CARDS.open(encoding="utf-8") as f:
        for line in f:
            want = json.loads(line)
            got = data.explain(want["nie"], today=BUILD_DATE)
            bad = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
            if bad:
                diffs.append((want["nie"], bad))
            n += 1
    assert n == 12663
    assert diffs == [], diffs[:20]


def test_complete_card_coverage_does_not_drop(data):
    recorded = {r["golongan"]: float(r["persen_lengkap"])
                for r in csv.DictReader((META / "_coverage_kartu.csv").open(encoding="utf-8"))}
    nies = q(data, "SELECT nie, golongan FROM id_bpom_obat_terdaftar WHERE substr(masa_berlaku,1,10) >= ?",
             (BUILD_DATE.isoformat(),))
    total, complete = Counter(), Counter()
    for nie, gol in nies:
        total[gol] += 1
        complete[gol] += bool(data.explain(nie, today=BUILD_DATE)["lengkap"])
    for gol, floor in (("Obat bebas", 85.2), ("Obat bebas terbatas", 85.6), ("Obat keras", 23.3)):
        assert recorded[gol] == floor
        assert round(100 * complete[gol] / total[gol], 1) >= floor, (gol, complete[gol], total[gol])


def test_every_yolo_hint_nie_exists_in_the_register(data):
    with YOLO_MAP.open(encoding="utf-8", newline="") as f:
        nies = [normalize_nie(r["nie"]) for r in csv.DictReader(f)]
    assert nies
    missing = [n for n in nies if data.product(n) is None]
    assert missing == []
