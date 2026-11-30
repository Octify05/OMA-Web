# Changelog

## Unreleased — Web UI (Streamlit, sky glass design)
- Restyled to the 'sky' reference: full-bleed generated sky, glass top bar + white CTA, serif hero, working pill search, laurel badges; browser suite 48/48.
- `app/` web app (5 pages), `services/drug_search.py` (read-only corpus search), `services/scan_pipeline.py`, `services/text_safety.py`; OCR auto-rotation (fixes BUG-003).
- Browser QA with Playwright/Edge: 46/46 checks passed (see QA_REPORT.md). Fixed: Streamlit legacy-pages bypass, corrupt-image preview crash, swallowed scan errors, JSON-array corpus text, heading anchor icons.

## Phase 2/3 foundation (earlier) — Phase 2 foundation (scaffold; Phase 1 audit NOT done)
- Project skeleton, config, security (upload magic-byte validation, text sanitizing).
- SQLAlchemy models/repositories (SQLite default); imports always `unverified`.
- Read-only audit CLI (`python -m data_pipeline.audit`), CSV importer (explicit column mapping, no guessed schema), PostgreSQL schema inspector/exporter.
- Services with tests: expiry parsing/status, fuzzy matching, duplicate-ingredient finder, explanation validator.
- Phase 3 (partial): `services/label_parser.py` (BPOM no., strength, form, expiry, batch from OCR text; candidates only) and `services/ocr_service.py` (lazy OpenCV preprocessing + EasyOCR; installed in project .venv: opencv-python-headless 5.1.0.95, easyocr 1.7.2, torch 2.15.0+cpu; import verified; stubbed + OpenCV preprocessing tests pass, 27 tests total). Real-image EasyOCR run pending model download.
- BPOM lookup/registry remains PENDING: no verified BPOM dataset or official source; no BPOM data fabricated. Phase 1 (Pharmasis audit) is NOT marked complete.
- Not yet implemented: working OCR run on real images, ChromaDB/RAG, LLM, gTTS, BPOM lookup, Streamlit UI, PDF export, semantic matching, Vercel adapter.
- Phase 1 blocked: no Pharmasis dump / CSVs were present in the project folder.
