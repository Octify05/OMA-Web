from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Imported data defaults to "unverified"; only an official-source handler may promote a record.
VERIFICATION_STATUSES = ("unverified", "partially_verified", "verified")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Medicine(Base):
    __tablename__ = "medicines"
    medicine_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    brand_name: Mapped[str] = mapped_column(String(300), index=True)
    generic_name: Mapped[str | None] = mapped_column(String(300), index=True)
    active_ingredients: Mapped[str | None] = mapped_column(Text)  # JSON list
    strength: Mapped[str | None] = mapped_column(String(200))
    dosage_form: Mapped[str | None] = mapped_column(String(100), index=True)
    drug_class: Mapped[str | None] = mapped_column(String(200), index=True)
    manufacturer: Mapped[str | None] = mapped_column(String(300))
    bpom_number: Mapped[str | None] = mapped_column(String(50), index=True)
    source_name: Mapped[str] = mapped_column(String(100))
    source_record_id: Mapped[str | None] = mapped_column(String(200))  # original ID preserved
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    __table_args__ = (Index("ix_med_source", "source_name", "source_record_id"),)


class MedicineSource(Base):
    __tablename__ = "medicine_sources"
    source_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    medicine_id: Mapped[int | None] = mapped_column(ForeignKey("medicines.medicine_id"), index=True)
    source_name: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    document_type: Mapped[str | None] = mapped_column(String(100))
    publication_date: Mapped[date | None] = mapped_column(Date)
    last_verified: Mapped[date | None] = mapped_column(Date)
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")


class MedicineDocument(Base):
    __tablename__ = "medicine_documents"
    document_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.medicine_id"), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("medicine_sources.source_id"))
    document_title: Mapped[str | None] = mapped_column(String(500))
    document_content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    ingestion_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ScanRecord(Base):
    __tablename__ = "scan_records"
    scan_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    image_reference: Mapped[str | None] = mapped_column(String(300))  # images are not stored by default
    ocr_text: Mapped[str | None] = mapped_column(Text)
    identified_medicine_id: Mapped[int | None] = mapped_column(ForeignKey("medicines.medicine_id"))
    confidence_score: Mapped[float | None] = mapped_column(Float)
    scan_status: Mapped[str] = mapped_column(String(30), default="pending")
    scan_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SavedMedicine(Base):
    __tablename__ = "saved_medicines"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.medicine_id"), index=True)
    nickname: Mapped[str | None] = mapped_column(String(200))
    expiry_date: Mapped[date | None] = mapped_column(Date)  # user-scanned package expiry, not master data
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ImportLog(Base):
    """Provenance: every import run, source version and skip reasons."""
    __tablename__ = "import_log"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(100))
    source_version: Mapped[str | None] = mapped_column(String(100))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    rows_read: Mapped[int] = mapped_column(default=0)
    rows_imported: Mapped[int] = mapped_column(default=0)
    rows_skipped: Mapped[int] = mapped_column(default=0)
    notes: Mapped[str | None] = mapped_column(Text)
