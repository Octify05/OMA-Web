# Changelog

## Unreleased — Name and ingredients from real photos
- User photos showed no name: a Panadol blister strip (the detector knows boxed packs only; small photo, OCR read "adol") and a US syrup label (product not in the 14 classes).
- OCR: small photos are enlarged (long side 2000 px, max 3x); a lone strength box ("7.5 mg") joins the ingredient on its row, also across a lone "USP" box. Auto-rotate no longer replaces a short correct upright read with noise (rotation must score 1.5x higher), and still runs when a sideways label yields a few confident symbols.
- Parser: strength skips dosing and pack-size lines ("5 to 10 mL", "473 mL"); new ingredient extraction from composition lines.
- `services/name_finder.py`: when the detector finds nothing, a known brand in the label text ("Panador" -> Panadol), else the largest text on the label. Results page shows the source of the name and the ingredients.
- Both user photos now give a name (Panadol; Coldcough with 3 ingredients and strengths). 66 unit tests pass; browser suite 40/40 (11 database checks skipped, DB unreachable). Scans are slower (first scan up to ~2 min on this machine).

## Unreleased — Package detector (trained AI model)
- Trained a YOLO26n detector on the Roboflow "Medicine Detection" v10 dataset (CC BY 4.0, 14 Indonesian OTC packages): `training/prepare_dataset.py` (copy + removes 21 train images whose source photo is also in valid/test), `training/train_detector.py`, separate `.venv-train` with CUDA PyTorch. Test split: mAP50 0.989, mAP50-95 0.796.
- `services/detection_service.py` + scan pipeline: the detected package fills Medicine name as Unverified (threshold 0.5; test photos 34/37 named, 3 not recognised, 0 wrong). Results page shows the detector confidence; About page credits the dataset. Detector failure never breaks a scan.
- Ultralytics 8.4.230 added to the app venv with `--no-deps` (keeps opencv-python-headless). Dockerfile and `.dockerignore` updated (Docker build not re-run).
- Tests: 50 unit tests pass (9 new). Browser suite 40/40 pass; 11 database checks skipped because the medicine database is unreachable from this machine.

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
