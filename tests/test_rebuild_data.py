import json
import sqlite3
import sys
from datetime import date

import pytest

from scripts import rebuild_data as rb
from services.medicine_data import DATA_DIR


def test_refuses_to_write_into_the_app_data_folder(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["rebuild_data.py", "--out", str(DATA_DIR)])
    assert rb.main() == 2


def test_rebuild_matches_build_stats_and_stores_no_status(tmp_path):
    if any(not (DATA_DIR / f"{t}.csv").is_file() for t in rb.TABLES):
        pytest.skip("OMA-datasets CSVs not installed in data/oma/")
    db = tmp_path / "oma_master.sqlite"
    rb.build_db(DATA_DIR, db)
    stat = rb.make_cards(db, tmp_path, date(2026, 12, 8))
    assert rb.verify(db, DATA_DIR / "id_penjelasan_bahan_aktif.csv") == []
    assert sum(n for n, _, _ in stat.values()) == 12663
    con = sqlite3.connect(db)
    for t in ("id_bpom_obat_terdaftar", "vision_yolo_class_to_bpom_nie"):
        assert "status_izin" not in [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
    con.close()
    shipped = DATA_DIR / "id_kartu_penjelasan_obat.jsonl"
    if shipped.is_file():
        assert (tmp_path / "id_kartu_penjelasan_obat.jsonl").read_text(encoding="utf-8").splitlines() == \
            shipped.read_text(encoding="utf-8").splitlines()
    first = json.loads((tmp_path / "id_kartu_penjelasan_obat.jsonl").open(encoding="utf-8").readline())
    assert first["izin_berlaku"] is True
