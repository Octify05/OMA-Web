from __future__ import annotations

import json
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from database.models import Medicine, SavedMedicine, ScanRecord


class MedicineRepository:
    def __init__(self, s: Session):
        self.s = s

    def add(self, m: Medicine) -> Medicine:
        self.s.add(m)
        self.s.flush()
        return m

    def get(self, medicine_id: int) -> Medicine | None:
        return self.s.get(Medicine, medicine_id)

    def search(self, q: str, dosage_form: str | None = None, limit: int = 50) -> list[Medicine]:
        like = f"%{q.strip()}%"
        stmt = select(Medicine).where(or_(
            Medicine.brand_name.ilike(like),
            Medicine.generic_name.ilike(like),
            Medicine.active_ingredients.ilike(like),
        ))
        if dosage_form:
            stmt = stmt.where(Medicine.dosage_form == dosage_form)
        return list(self.s.scalars(stmt.limit(limit)))

    def all(self) -> list[Medicine]:
        return list(self.s.scalars(select(Medicine)))

    @staticmethod
    def ingredients(m: Medicine) -> list[str]:
        return json.loads(m.active_ingredients) if m.active_ingredients else []


class SavedMedicineRepository:
    def __init__(self, s: Session):
        self.s = s

    def save(self, medicine_id: int, nickname: str | None = None,
             expiry: date | None = None) -> SavedMedicine:
        row = SavedMedicine(medicine_id=medicine_id, nickname=nickname, expiry_date=expiry)
        self.s.add(row)
        self.s.flush()
        return row

    def list(self) -> list[SavedMedicine]:
        return list(self.s.scalars(select(SavedMedicine)))

    def remove(self, saved_id: int) -> bool:
        row = self.s.get(SavedMedicine, saved_id)
        if row:
            self.s.delete(row)
        return row is not None


class ScanRepository:
    def __init__(self, s: Session):
        self.s = s

    def add(self, **kw) -> ScanRecord:
        r = ScanRecord(**kw)
        self.s.add(r)
        self.s.flush()
        return r

    def list(self) -> list[ScanRecord]:
        return list(self.s.scalars(select(ScanRecord).order_by(ScanRecord.scan_date.desc())))

    def delete(self, scan_id: int) -> bool:
        r = self.s.get(ScanRecord, scan_id)
        if r:
            self.s.delete(r)
        return r is not None

    def clear(self) -> int:
        rows = self.list()
        for r in rows:
            self.s.delete(r)
        return len(rows)
