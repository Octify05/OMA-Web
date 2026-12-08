"""NIE-keyed medicine data (services/medicine_data.py) and its use by the existing lookups.
Tests marked `real` need data/oma/oma_master.sqlite(.zip) from the OMA-datasets package; they skip without it."""
import re
from datetime import date

import pytest

from services import drug_search, scan_pipeline
from services import detection_service as ds
from services import medicine_data as md
from services.detection_service import Detection
from services.label_parser import parse_label_text
from services.medicine_data import (VISIBLE_PAIRS, InteractionResult, interactions_text, normalize_nie,
                                    source_line)

PROCOLD = "DTL1111641504A1"     # PROCOLD FLU & BATUK
VICKS_44 = "DTL0304518837A1"    # Doxylamine has no plain-language explanation yet
NUTRANAK = "DBL0103603937A1"    # only ingredient (guaifenesin) has no DDInter id
DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|ml|tablet|kaplet|kapsul|kali|sendok)\b", re.I)


@pytest.fixture(scope="module")
def data():
    try:
        return md.MedicineData.open_default()
    except md.MedicineDataUnavailable:
        pytest.skip("OMA master database not present in data/oma/")


# ---- NIE normalization
@pytest.mark.parametrize("raw, key", [
    ("DTL1111641504A1", "DTL1111641504A1"),
    ("dtl 1111641504 a1", "DTL1111641504A1"),
    ("DTL-1111.641504/A1", "DTL1111641504A1"),
    ("  Reg. No: dbl9624502804a1 ", "REGNODBL9624502804A1"),  # only normalizes; does not extract
    ("", ""), (None, ""),
])
def test_normalize_nie(raw, key):
    assert normalize_nie(raw) == key


# ---- explain()
def test_explain_procold(data):
    card = data.explain("dtl 1111-641504 a1")
    assert card["ditemukan"] and card["nie"] == PROCOLD and card["nama"] == "PROCOLD FLU & BATUK"
    assert [i["bahan"] for i in card["isi"]] == ["Dextromethorphan", "Paracetamol", "Phenylephrine"]
    assert card["golongan"] == "Obat bebas terbatas" and card["izin_berlaku"] is True
    assert "23 Feb 2031" in card["status_bpom"]
    assert card["belum_ada_penjelasan"] == [] and card["lengkap"] is True
    assert any("paracetamol" in w for w in card["hati_hati"])  # combination rule: double paracetamol


def test_unknown_nie_is_not_found_and_never_guessed(data):
    card = data.explain("XYZ0000000000A1")
    assert card["ditemukan"] is False and "tidak ditemukan" in card["pesan"]
    assert data.record("XYZ0000000000A1") is None            # Database page: existing 'Record not found' path
    assert data.product("XYZ0000000000A1") is None
    assert drug_search.get_drug(data, "XYZ0000000000A1") is None


def test_ingredient_without_explanation_returns_only_what_is_known(data):
    card = data.explain(VICKS_44)
    assert [i["bahan"] for i in card["isi"]] == ["Dextromethorphan"]
    assert [k["bahan"] for k in card["belum_ada_penjelasan"]] == ["Doxylamine"]
    assert card["lengkap"] is False and card["pesan_belum_lengkap"]
    rec = data.record(VICKS_44)
    assert "Doxylamine" in rec["uses"] and "belum tersedia" in rec["uses"]
    assert "Doxylamine (" not in rec["uses"]  # no invented class/use for it


# ---- interactions
def test_empty_ddi_result_means_no_data_never_safe(data):
    res = data.interactions(NUTRANAK)
    assert res.has_data is False and res.unmapped == ["Guaifenesin"]
    text = data.record(NUTRANAK)["interactions"]
    assert "tidak ada data" in text.lower() and "bukan berarti aman" in text
    assert not re.search(r"\b(tidak ada interaksi|aman digunakan|no interaction|safe)\b", text, re.I)


def test_empty_interaction_text_without_database():
    text = interactions_text(InteractionResult())
    assert "tidak ada data" in text.lower() and "bukan berarti aman" in text


def test_procold_interactions_list_major_moderate_and_count_the_rest(data):
    res = data.interactions(PROCOLD)
    assert res.has_data and res.count("Major") > 0 and res.count("Moderate") > 0 and res.other_count > 0
    text = data.record(PROCOLD)["interactions"]
    assert "Paracetamol, Major" in text and "pasangan lain" in text and "DDInter" in text
    assert "Minor (" not in text and "Unknown (" not in text  # those are counted, not listed
    assert any("paracetamol" in w for w in res.combination_warnings)


def test_interaction_text_caps_visible_pairs_major_first_and_counts_the_rest():
    inter = InteractionResult(by_ingredient={
        "A": {"Major": [f"a{i}" for i in range(10)], "Moderate": [f"am{i}" for i in range(20)]},
        "B": {"Major": [f"b{i}" for i in range(8)]}})
    text = interactions_text(inter)
    listed = [p.strip(" .") for ln in text.splitlines() if ln.startswith("- ") and "): " in ln
              for p in ln.split("): ", 1)[1].split(",")]
    assert len(listed) == VISIBLE_PAIRS
    assert all(not p.startswith("am") for p in listed)  # 18 Major pairs fill the cap before any Moderate
    assert "- A, Major (10): a0, a1, a2, a3, a4, a5, a6, a7." in text  # ingredients take turns
    assert "- B, Major (8): b0, b1, b2, b3, b4, b5, b6." in text
    assert f"dan {10 + 8 + 20 - VISIBLE_PAIRS} pasangan Major/Moderate lainnya" in text
    assert inter.count("Major") == 18 and inter.count("Moderate") == 20  # data itself stays complete


# ---- records for the existing Database page
def test_record_maps_onto_existing_sections_and_keeps_status_as_data(data):
    rec = data.record(PROCOLD)
    for key in ("id", "name", "generic_name", "drug_class", "source", "url", "uses", "warnings",
                "before_taking", "dosage", "side_effects", "interactions"):
        assert key in rec
    assert rec["id"] == PROCOLD and "PARACETAMOL" in rec["generic_name"] and rec["url"] == ""
    assert "snapshot" in rec["before_taking"] and "2026-09-07" in rec["before_taking"]
    assert rec["izin_berlaku"] is True and rec["masa_berlaku"] == "2031-02-23" and rec["snapshot_date"] == "2026-09-07"
    assert "DDInter" in rec["source"] and "snapshot dated 2026-09-07" in rec["source"]


def test_snapshot_date_comes_from_the_data(data):
    src = data.db.execute("SELECT DISTINCT source FROM id_bpom_obat_terdaftar").fetchall()
    assert len(src) == 1 and "snapshot 2026-09-07" in src[0][0]
    assert data.snapshot_date() == "2026-09-07"
    assert source_line(None).startswith("BPOM register snapshot (date unknown)")


def test_search_rows_carry_nie_and_manufacturer(data):
    hits = drug_search.search_drugs(data, "paracetamol")
    assert all(h.nie == h.id and h.maker for h in hits[:5])
    assert len({(h.name, h.generic_name, h.drug_class) for h in hits[:5]}) < 5  # rows that only NIE/maker tell apart
    assert len({(h.nie, h.maker) for h in hits[:5]}) == 5


def test_records_never_contain_doses(data):
    nies = [r[0] for r in data.db.execute(
        "SELECT nie FROM id_bpom_obat_terdaftar WHERE status_izin='Berlaku' ORDER BY nie LIMIT 400")]
    for nie in nies + [PROCOLD, VICKS_44]:
        rec = data.record(nie)
        assert rec["dosage"] == ""
        for key in ("uses", "warnings", "before_taking", "side_effects"):
            assert not DOSE.search(rec[key]), (nie, key, DOSE.search(rec[key]).group(0))


def test_search_and_yolo_hint(data):
    hits = drug_search.search_drugs(data, "procold")
    assert hits and all(h.name.startswith("PROCOLD") for h in hits[:3]) and hits[0].id.startswith("DTL")
    assert [p.nie for p in data.yolo_candidates("procold_bungkus")] == ["DTL2211647317A1", "DTL1611644904A1", PROCOLD]
    assert data.yolo_candidates("not_a_class") == []
    assert drug_search.count_drugs(data) == 14869


def test_scan_candidates_nie_first_then_yolo_hint_no_duplicates(data, monkeypatch):
    monkeypatch.setattr(scan_pipeline, "scan_with_details",
                        lambda b, m: (parse_label_text("PROCOLD\nReg. DTL1111641504A1"), [], 0))
    monkeypatch.setattr(ds, "detect", lambda b: [Detection("procold_bungkus", "Procold", 0.9, (0, 0, 1, 1))])
    rep = scan_pipeline.run_scan(b"img", 10, engine=data, today=date(2026, 12, 8))
    ids = [c.id for c in rep.candidates]
    assert ids[0] == PROCOLD and len(ids) == len(set(ids))
    assert {"DTL2211647317A1", "DTL1611644904A1"} <= set(ids)
    assert rep.bpom_status == "pending"  # never "verified"
    assert rep.nie_lookup == "found" and rep.nie_match.id == PROCOLD and rep.nie_match.reg_status == "valid"


def test_scan_unknown_nie_and_no_detection_gives_no_candidates(data, monkeypatch):
    monkeypatch.setattr(scan_pipeline, "scan_with_details",
                        lambda b, m: (parse_label_text("QXZOLAMIN kaplet\nReg. DTL0000000000A1"), [], 0))  # invented name
    monkeypatch.setattr(ds, "detect", lambda b: [])
    rep = scan_pipeline.run_scan(b"img", 10, engine=data)
    assert rep.candidates == [] and rep.nie_lookup == "not_found"


# ---- AI rephrase guard (unconnected)
CARD = {"ditemukan": True, "nama": "PROCOLD FLU & BATUK", "nie": PROCOLD, "bentuk": "KAPLET",
        "status_bpom": "Terdaftar", "golongan": "Obat bebas terbatas", "arti_golongan": "x", "ringkasan": "Untuk flu.",
        "isi": [{"bahan": "Paracetamol", "golongan_bahan": "a", "untuk_apa": "b", "cara_kerja": "c"}],
        "belum_ada_penjelasan": [], "pesan_belum_lengkap": None, "reaksi_umum": ["Mual"], "segera_ke_dokter": [],
        "hati_hati": [], "catatan": "Informasi umum."}


def test_rephrase_passes_when_only_card_facts():
    ok = "**PROCOLD FLU & BATUK** — Terdaftar\nParacetamol menurunkan demam. Ikuti aturan pakai di kemasan."
    assert md.check_rephrase(ok, CARD) == [] and md.safe_rephrase(CARD, ok) == ok


def test_rephrase_rejects_new_ingredient_or_dose_and_falls_back_to_to_text():
    assert md.check_rephrase("Berisi paracetamol dan ibuprofen.", CARD)
    assert md.check_rephrase("Minum 500 mg tiga kali sehari.", CARD)
    fallback = md.MedicineData.to_text(CARD)
    assert md.safe_rephrase(CARD, "Minum 500 mg.") == fallback
    assert md.safe_rephrase(CARD, "") == fallback and md.safe_rephrase(CARD, None) == fallback


def test_rephrase_never_used_for_unknown_nie():
    nf = {"ditemukan": False, "nie": "X", "pesan": "Nomor izin edar ini tidak ditemukan."}
    assert md.safe_rephrase(nf, "Obat ini aman.") == nf["pesan"]


def test_system_prompt_loaded_from_package():
    p = md.ai_system_prompt()
    assert p.startswith("Kamu adalah asisten obat OMA") and "ATURAN WAJIB" in p
    assert "<kartu>" in md.ai_user_message(CARD)
