"""Results page text: expiry tags, the registration-number check and the registration status of possible matches."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.components import ui
from services import drug_search, medicine_data, scan_pipeline
from services.drug_search import DrugSummary
from services.expiry_service import ExpiryStatus, expiry_status
from services.label_parser import parse_label_text
from services.medicine_data import MedicineData

TODAY = date(2026, 12, 8)
DATED = "dated 2026‑09‑07"


def _row(**kw):
    base = dict(id="X", name="TESTOL", generic_name="PARACETAMOL", drug_class="Obat bebas", source="", url="",
                nie="DBL0000000001A1", maker="PT TEST")
    return DrugSummary(**{**base, **kw})


# ---- 1. expiry tags
@pytest.mark.parametrize("days, pill, label", [
    (365, "review", "Needs review"),
    (30, "soon", "Expires soon"),
    (-1, "expired", "Expired"),
])
def test_expired_and_soon_get_their_own_tags(days, pill, label):
    res = expiry_status(TODAY + timedelta(days=days), TODAY)
    status = ui.EXPIRY_STATUS[ExpiryStatus(res.status).value]
    assert status == pill and f">{label}<" in ui.pill(status)


def test_expired_tag_differs_from_valid_and_unknown_has_none():
    assert ui.EXPIRY_STATUS["expired"] != ui.EXPIRY_STATUS["valid"]
    assert ui.EXPIRY_STATUS[expiry_status(None, TODAY).status.value] == "none"


# ---- 2. registration number looked up in the snapshot
def test_number_found_says_snapshot_third_party_and_not_proof():
    status, note = ui.nie_check("found", _row(reg_status="valid", reg_until="2031-02-23"), DATED)
    assert status == "unverified"
    assert note.startswith("Found in the BPOM register snapshot dated 2026‑09‑07 (third-party copy): TESTOL")
    assert "registration valid until 2031‑02‑23" in note and "does not prove the pack is genuine" in note
    assert "official" not in note.lower() and "live" not in note.lower() and "safe" not in note.lower()


def test_number_found_with_expired_registration_gets_a_red_tag():
    status, note = ui.nie_check("found", _row(reg_status="expired", reg_until="2024-05-01"), DATED)
    assert status == "reg_expired" and "registration expired on 2024‑05‑01" in note
    assert ui.STATUS["reg_expired"][0] == "alert"


def test_number_not_found_is_flagged():
    status, note = ui.nie_check("not_found", None, DATED)
    assert status == "not_found" and ">Not found<" in ui.pill(status)
    assert note.startswith("Not found in the BPOM register snapshot dated 2026‑09‑07 (third-party copy).")
    assert "misread" in note and "cekbpom.pom.go.id" in note


def test_number_not_checked_and_no_number():
    assert ui.nie_check("unchecked", None, DATED)[0] == "pending"
    assert ui.nie_check("", None, DATED) == ("none", "No registration number was found in the label text.")


# ---- 3. registration status in the possible-matches rows
def test_match_rows_carry_registration_status():
    assert ui.registration_meta(_row(reg_status="valid", reg_until="2031-02-23")).endswith(
        "PT TEST &middot; registration valid until 2031‑02‑23")
    assert ui.registration_meta(_row(reg_status="expired", reg_until="2024-05-01")).endswith(
        "&middot; registration expired on 2024‑05‑01")
    assert ui.registration_meta(_row(reg_status="unknown")).endswith("&middot; registration date not in the data")
    assert ui.registration_meta(_row()) == ui.record_meta(_row())  # legacy rows: unchanged


def test_match_row_name_is_escaped_in_the_note():
    _, note = ui.nie_check("found", _row(name="<img src=x onerror=alert(1)>", reg_status="valid",
                                         reg_until="2031-02-23"), DATED)
    row = ui.field_row("BPOM registration number", "DBL0000000001A1", "unverified", note)
    assert "<img" not in row and "&lt;img" in row


def _tiny_db(path, masa):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE id_bpom_obat_terdaftar (nie, nama_produk, jenis, golongan, asal, bentuk_sediaan, kekuatan, "
              "kemasan, komposisi, pendaftar, tanggal_terbit, masa_berlaku, status_izin, source)")
    c.execute("CREATE TABLE id_bpom_obat_bahan_aktif (nie, urutan, bahan_aktif_asli, bahan_aktif_norm, rxnorm_rxcui, "
              "rxnorm_name, atc_code, ddinter_id)")
    c.execute("INSERT INTO id_bpom_obat_terdaftar VALUES ('DBL0000000001A1','TESTOL','Obat','Obat bebas','Lokal',"
              "'TABLET','','DUS','PARACETAMOL','PT TEST','2020-01-01',?,'Berlaku','BPOM (snapshot 2026-09-07)')", (masa,))
    c.commit(); c.close()
    return MedicineData(path)


@pytest.mark.parametrize("masa, status, until", [
    ("2031-02-23 00:00:00", "valid", "2031-02-23"),
    ("2024-05-01", "expired", "2024-05-01"),
    (None, "unknown", ""),
])
def test_summary_carries_status_and_date_from_the_data(tmp_path, monkeypatch, masa, status, until):
    monkeypatch.setattr(medicine_data, "_today", lambda: TODAY)
    s = drug_search.from_product(_tiny_db(tmp_path / "t.sqlite", masa).product("DBL0000000001A1"))
    assert (s.reg_status, s.reg_until) == (status, until)


@pytest.mark.parametrize("text, lookup", [
    ("TESTOL\nReg. DBL0000000001A1", "found"),
    ("TESTOL\nReg. DBL9999999999A1", "not_found"),
    ("TESTOL kaplet", ""),
])
def test_scan_records_the_number_lookup(tmp_path, monkeypatch, text, lookup):
    monkeypatch.setattr(medicine_data, "_today", lambda: TODAY)
    data = _tiny_db(tmp_path / "t.sqlite", "2031-02-23")
    monkeypatch.setattr(scan_pipeline, "scan_with_details", lambda b, m: (parse_label_text(text), [], 0))
    monkeypatch.setattr(scan_pipeline.detection_service, "detect", lambda b: [])
    rep = scan_pipeline.run_scan(b"img", 10, engine=data, today=TODAY)
    assert rep.nie_lookup == lookup
    if lookup == "found":
        assert rep.nie_match.name == "TESTOL" and rep.nie_match.reg_status == "valid"
        assert rep.candidates[0].id == "DBL0000000001A1"
    else:
        assert rep.nie_match is None


def test_scan_without_data_marks_the_number_unchecked(monkeypatch):
    monkeypatch.setattr(scan_pipeline, "scan_with_details",
                        lambda b, m: (parse_label_text("TESTOL\nReg. DBL0000000001A1"), [], 0))
    monkeypatch.setattr(scan_pipeline.detection_service, "detect", lambda b: [])
    assert scan_pipeline.run_scan(b"img", 10, engine=None, today=TODAY).nie_lookup == "unchecked"


# ---- 7. summary line at the top
def test_summary_line_for_an_expired_pack_with_an_unknown_number():
    level, line, actions = ui.scan_summary("expired", date(2025, 3, 31), "not_found", None, 3)
    assert level == "alert"
    assert line == "Expired on 31 Mar 2025 · registration number not in BPOM snapshot · 3 possible matches"
    assert actions[0].startswith("The expiry date on the label has passed. Do not use this medicine")
    assert "cekbpom.pom.go.id" in actions[1]


def test_summary_line_flags_an_expired_registration_and_expiring_soon():
    level, line, actions = ui.scan_summary("expiring_soon", date(2027, 1, 31), "found",
                                           _row(reg_status="expired", reg_until="2024-05-01"), 1)
    assert level == "alert"  # the registration problem outranks "expires soon"
    assert line == ("Expires soon, on 31 Jan 2027 · registration number found in BPOM snapshot, registration expired"
                    " · 1 possible match")
    assert len(actions) == 2


def test_summary_line_with_nothing_wrong_makes_no_safety_claim():
    level, line, actions = ui.scan_summary("valid", date(2027, 3, 31), "found",
                                           _row(reg_status="valid", reg_until="2031-02-23"), 0)
    assert level == "plain"
    assert line == "Expires on 31 Mar 2027 · registration number found in BPOM snapshot · no possible matches"
    assert actions == ["Check each detail below against the package."]
    assert not any(w in (line + " ".join(actions)).lower() for w in ("safe", "genuine", "verified", "official"))


def test_summary_line_when_nothing_could_be_read():
    level, line, _ = ui.scan_summary("unknown", None, "", None, 0)
    assert (level, line) == ("plain", "Expiry date not read · no registration number read · no possible matches")
    assert ui.scan_summary("unknown", None, "unchecked", None, 0)[1].startswith(
        "Expiry date not read · registration number not checked")


def test_summary_card_is_escaped():
    out = ui.summary_card("alert", "<b>x</b>", ["<img src=x onerror=alert(1)>"])
    assert "<b>x" not in out and "<img" not in out and 'class="r-summary alert"' in out


# ---- 8. text readability is secondary and explained
def test_stat_row_is_small_text_not_a_big_number():
    out = ui.stat_row("Text readability", "85%", "not whether the medicine is right")
    assert 'class="r-stat"' in out and "g-big" not in out and "not whether the medicine is right" in out
