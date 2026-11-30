import json

from data_pipeline.csv_importer import import_medicines_csv
from data_pipeline.deduplicator import group_duplicates
from database.connection import init_db, make_engine, session_scope
from database.models import ImportLog, Medicine
from database.repositories import MedicineRepository, SavedMedicineRepository, ScanRepository

# Synthetic TEST FIXTURE (invented products), not real medicine data.
CSV = "Nama Obat,Zat Aktif,Kekuatan,Bentuk,ID\nZetamol,Alphacetin,500 mg,Tablet,A1\n,Foo,1 mg,Tablet,A2\nZetamol,Alphacetin,500 mg,Tablet,A3\n"


def _engine():
    e = make_engine("sqlite:///:memory:")
    init_db(e)
    return e


def test_csv_import_unverified_preserves_ids_and_logs_skips(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text(CSV, encoding="utf-8")
    e = _engine()
    res = import_medicines_csv(e, p, {"brand_name": "nama_obat", "active_ingredients": "zat_aktif",
                                      "strength": "kekuatan", "dosage_form": "bentuk"},
                               "test_fixture", id_column="id")
    assert res["imported"] == 2 and res["skipped"] == 1
    with session_scope(e) as s:
        meds = MedicineRepository(s).all()
        assert {m.source_record_id for m in meds} == {"A1", "A3"}
        assert all(m.verification_status == "unverified" for m in meds)
        assert json.loads(meds[0].active_ingredients) == ["alphacetin"]
        log = s.query(ImportLog).one()
        assert log.rows_skipped == 1 and "empty brand_name" in log.notes
        # duplicates detected but nothing dropped
        groups = group_duplicates([{"brand_name": m.brand_name, "strength": m.strength,
                                    "dosage_form": m.dosage_form, "manufacturer": m.manufacturer} for m in meds])
        assert len(groups) == 1 and len(meds) == 2


def test_saved_and_history_crud():
    e = _engine()
    with session_scope(e) as s:
        m = MedicineRepository(s).add(Medicine(brand_name="Zetamol", source_name="t"))
        sv = SavedMedicineRepository(s)
        row = sv.save(m.medicine_id, "pagi")
        assert len(sv.list()) == 1
        assert sv.remove(row.id) and not sv.list()
        sc = ScanRepository(s)
        sc.add(ocr_text="x"); sc.add(ocr_text="y")
        assert sc.clear() == 2 and not sc.list()
