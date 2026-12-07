"""Registration status is worked out at query time from masa_berlaku and today's date, never read from storage."""
import sqlite3
from datetime import date, timedelta

import pytest

from services import medicine_data
from services.medicine_data import UNKNOWN_STATUS_TEXT, MedicineData, registration_status

TODAY = date(2026, 12, 8)


@pytest.mark.parametrize("masa, expected", [
    ((TODAY + timedelta(days=1)).isoformat(), "valid"),       # expires tomorrow
    (TODAY.isoformat(), "valid"),                              # last valid day
    ((TODAY - timedelta(days=1)).isoformat(), "expired"),     # expired yesterday
    ("2026-12-09 00:00:00", "valid"),
    (None, "unknown"), ("", "unknown"), ("nan", "unknown"), ("2026-13-45", "unknown"), ("31/12/2030", "unknown"),
])
def test_registration_status(masa, expected):
    assert registration_status(masa, TODAY) == expected


def _tiny_db(path, masa):
    """A register with one product whose stored status deliberately says 'Berlaku'."""
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE id_bpom_obat_terdaftar (nie, nama_produk, jenis, golongan, asal, bentuk_sediaan, kekuatan, "
              "kemasan, komposisi, pendaftar, tanggal_terbit, masa_berlaku, status_izin, source)")
    c.execute("CREATE TABLE id_bpom_obat_bahan_aktif (nie, urutan, bahan_aktif_asli, bahan_aktif_norm, rxnorm_rxcui, "
              "rxnorm_name, atc_code, ddinter_id)")
    c.execute("INSERT INTO id_bpom_obat_terdaftar VALUES ('DBL0000000001A1','TESTOL','Obat','Obat bebas','Lokal',"
              "'TABLET','','DUS','PARACETAMOL','PT TEST','2020-01-01',?,'Berlaku','BPOM (snapshot 2026-09-07)')", (masa,))
    c.execute("INSERT INTO id_bpom_obat_bahan_aktif VALUES ('DBL0000000001A1',1,'PARACETAMOL','paracetamol',161,"
              "'acetaminophen','N02BE01','DDInter14')")
    c.commit(); c.close()
    return MedicineData(path)


@pytest.mark.parametrize("masa, valid, label", [
    ((TODAY + timedelta(days=1)).isoformat(), True, "Berlaku"),
    ((TODAY - timedelta(days=1)).isoformat(), False, "Kedaluwarsa"),
    (None, None, "Tidak diketahui"),
])
def test_stored_status_is_ignored(tmp_path, monkeypatch, masa, valid, label):
    monkeypatch.setattr(medicine_data, "_today", lambda: TODAY)
    data = _tiny_db(tmp_path / "t.sqlite", masa)
    card = data.explain("DBL0000000001A1")
    assert card["izin_berlaku"] is valid
    assert data.product("DBL0000000001A1").status_izin == label
    if valid is None:
        assert card["status_bpom"] == UNKNOWN_STATUS_TEXT and "berlaku sampai" not in card["status_bpom"]
    elif valid:
        assert card["status_bpom"].startswith("Terdaftar di BPOM, izin berlaku sampai")
    else:
        assert card["status_bpom"].startswith("Izin edar sudah habis sejak")


def test_real_record_status_moves_with_the_date():
    pytest.importorskip("sqlite3")
    try:
        data = MedicineData.open_default()
    except Exception:
        pytest.skip("medicine data not available")
    nie = "DTL1111641504A1"  # Procold, masa_berlaku 2031-02-23
    assert data.record(nie, today=date(2031, 2, 22))["status_izin"] == "Berlaku"
    gone = data.record(nie, today=date(2031, 2, 24))
    assert gone["status_izin"] == "Kedaluwarsa" and gone["izin_berlaku"] is False
    assert "habis sejak 23 Feb 2031" in gone["warnings"]
