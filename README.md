# OMA (Obat Aman)

Medicine-label reader and plain-language Indonesian medicine information. Informational only; not medical advice.
Pharmasis is a reference only; OMA is an independent application.

**Status:** working prototype. OCR label scan, a trained package detector (14 Indonesian medicines) and a
read-only medicine database in a Streamlit web UI (browser-tested, see [QA_REPORT.md](QA_REPORT.md)). The Phase 1 data audit is NOT complete.
See [CHANGELOG.md](CHANGELOG.md) for what exists and what does not.

---

## Quick start: from pulling the code to running it

### 1. Requirements
- **Python 3.11 or newer** (developed and tested on 3.13), with `pip`
- **Git**
- **About 3 GB of free disk space** (PyTorch is pulled in by EasyOCR) and **about 2 GB of free RAM** (the OCR model is heavy)
- Internet on first run (EasyOCR downloads its models, about 100 MB)
- Windows is the primary platform. Linux/macOS commands are given where they differ.

### 2. Pull the source code
```
git clone <your-repo-url> OMA-Project
cd OMA-Project
```
Already cloned? Update it with `git pull`.

### 3. Create a virtual environment
Windows (PowerShell or cmd):
```
python -m venv .venv
.venv\Scripts\activate
```
Linux / macOS:
```
python3 -m venv .venv
source .venv/bin/activate
```
If PowerShell blocks activation: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again.

### 4. Install dependencies
```
pip install -r requirements.txt
pip install --no-deps ultralytics==8.4.230
```
This installs Streamlit, OpenCV (headless), EasyOCR (with PyTorch CPU), SQLAlchemy, pandas, rapidfuzz, pytest and
Playwright (Playwright is only needed for browser QA). It takes several minutes the first time.

The second line adds Ultralytics, which runs the package detector. `--no-deps` is deliberate: Ultralytics would
otherwise install `opencv-python`, which clashes with `opencv-python-headless`. Its other dependencies are already in
`requirements.txt`. Without it the app still runs; scans then say package recognition is unavailable.

### 5. Configure the environment
```
copy .env.example .env        # Windows
cp .env.example .env          # Linux / macOS
```
Open `.env` and set what you need. **Never commit `.env`** (it is git-ignored).

| Variable | Needed for | Notes |
|---|---|---|
| `OMA_SOURCE_DATABASE_URL` | Legacy only | The old PostgreSQL corpus. The app no longer reads it (see "Medicine data" below); kept for the audit tooling and its tests. |
| `OMA_MAX_UPLOAD_MB` | Scan page | Default 8 |
| `OMA_SQLITE_PATH` | Local app database | Default `data/processed/oma.sqlite` |
| `OMA_LLM_*` | Nothing yet | Reserved for future explanations. Leave empty. |

**Medicine data.** The app reads the OMA-datasets package locally. Put `oma_master.sqlite.zip` in `data/oma/`
(it is unzipped there on first use; both files are git-ignored, about 10 MB zipped / 57 MB unzipped). Without it the app
still runs: scanning works, and the Medicine Database page shows its "not reachable" message.

Check it with one command. It exits with an error and says what to do if the zip is missing or broken:
```
python scripts/check_setup.py
```

To rebuild the database and the explanation cards from the OMA-datasets CSVs (copied into `data/oma/`, git-ignored)
and check every count against `data/oma_meta/_build_stats.json`:
```
python scripts/rebuild_data.py
```
It writes a new file in `data/oma/rebuilt/` and never replaces the app's database. It stores no registration status;
the app works the status out from the expiry date (`masa_berlaku`) at query time.

### 6. Check the installation (optional but recommended)
```
python -m pytest -q
```
All tests should pass (92 at the time of writing). Tests that need the medicine data skip when `data/oma/` is empty. The real-model accuracy test is skipped unless the dataset copy
from step "Train the package detector" exists.

### 7. Run the app
```
streamlit run app/main.py
```
Open **http://localhost:8501**. To use another port: `streamlit run app/main.py --server.port 8502`.

- Pages: **home**, **scan**, **results**, **database**, **about**.
- The **first scan is slow** (roughly 15-45 s) because the OCR model loads and, on first ever use, downloads.
  Later scans are faster.
- Stop the server with `Ctrl+C`.

### 8. Try it
1. Open **scan**, drag in a clear JPG/PNG photo of a medicine label (max 8 MB, max 50 megapixels).
2. Click **Scan Medicine**. The **results** page shows what was read, each field labelled Unverified / Pending / Not detected.
   If the package is one of the 14 the detector knows, its name appears with the detector's confidence.
3. Open **database** and search a medicine name (for example `paracetamol`).

---

## Troubleshooting
| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | The virtual environment is not active, or `pip install -r requirements.txt` did not finish. |
| Scan fails with "Something went wrong" | Check the terminal running Streamlit: the real error is logged there. The most common cause is low memory or low disk space (the OCR model needs about 2 GB RAM). Close other apps and retry. |
| Page shows no styling and a plain sidebar | Do not create a folder named `pages/` next to `app/main.py`. Streamlit would auto-run it as legacy pages and bypass the app shell. The views live in `app/views/`. |
| "The medicine database is not reachable" | `data/oma/oma_master.sqlite.zip` is missing, or it could not be unzipped (check free disk space). The Streamlit terminal logs the reason. |
| EasyOCR download hangs or fails | Check your internet connection and rerun. Models are cached in `~/.EasyOCR/model`. |
| `UnicodeEncodeError` in a Windows console | Set `PYTHONIOENCODING=utf-8` before running scripts. |

---

## Project layout
```
app/                 Streamlit UI: main.py (shell + navigation), views/ (5 pages), components/, styles/oma.css
services/            OCR (ocr_service), package detector (detection_service), label parser, scan pipeline,
                     drug search, expiry, matching, validators
models/              medicine_detector.pt (trained weights) + medicine_detector.json (classes, scores, dataset credit)
training/            prepare_dataset.py, train_detector.py, requirements-train.txt
core/                config, security (upload validation), logging, exceptions
database/            SQLAlchemy models/repositories (local SQLite)
data_pipeline/       audit CLI, CSV importer, PostgreSQL inspector, normalizers
data/raw/            your source files (never modified, git-ignored)
data/processed/      generated reports and local DB (git-ignored); AUDIT.md / FINDINGS.md
tests/               unit tests; tests/e2e/qa_browser.py is the real-browser QA script
```

## Browser QA (optional)
With the server running, in a second terminal:
```
python tests/e2e/qa_browser.py            # visible Microsoft Edge window
python tests/e2e/qa_browser.py --headless
```
It uses the Microsoft Edge already installed on Windows (no browser download), writes screenshots and
`results.json` to `qa_evidence/`, and uses synthetic label images only.

## Train the package detector (optional)
The trained weights are already in `models/`. Retrain only to change or extend the model.

1. Download the dataset [Medicine Detection v10](https://universe.roboflow.com/innovisionaries-team-bbj4a/medicine-detection-d4vem)
   (Roboflow Universe, CC BY 4.0) in **YOLO26** format and unzip it, e.g. to `Downloads/Medicine_Detection.v10i.yolo26`.
2. Create a separate training environment, so the app keeps its CPU-only PyTorch:
   ```
   python -m venv .venv-train
   .venv-train\Scripts\activate
   pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128   # NVIDIA GPU; skip for CPU
   pip install -r training/requirements-train.txt
   ```
3. Copy the dataset into `data/datasets/medicine_detection/` and remove leaked photos. The source folder is only read.
   Training copies of photos that also appear in valid/test are left out, so scores measure unseen photos:
   ```
   python training/prepare_dataset.py --src <path-to-unzipped-dataset>
   ```
4. Train and evaluate (about 10 minutes on an RTX 4060 laptop GPU; use `--device cpu` without a GPU):
   ```
   python training/train_detector.py --model yolo26n.pt --epochs 100 --device 0
   ```
   This writes `models/medicine_detector.pt` and `models/medicine_detector.json`. Curves and confusion matrices go to
   `runs/detect/` (git-ignored).

Current model (`yolo26n`, trained 2026-12-08): test mAP50 0.989, mAP50-95 0.796. On the 37 single-package test photos at
the app's 50% threshold: 34 named correctly, 3 not recognised, 0 given a wrong name.

Licence note: Ultralytics is AGPL-3.0. Offering the app to others over a network may require publishing its source
under AGPL or buying an Ultralytics licence. The dataset is CC BY 4.0 and must be credited (done on the About page).

## Medicine data layer
`services/medicine_data.py` reads `data/oma/oma_master.sqlite` read-only, keyed by the BPOM registration number (NIE,
uppercase, letters and digits only). It fills what the existing screens already show:
- **Database page:** search by product name or registered composition; a record's sections come from
  `Explainer.explain(nie)` (`services/oma_kb/`), its Interactions section from DDInter via the ingredient crosswalk plus
  `combination_rules()`. The Dosage section is always empty: OMA returns no doses.
- **Scan → Possible matches:** the NIE read from the label (exact), then the detector class's candidate NIEs
  (`data/vision_yolo_class_to_bpom_nie.csv`, a hint only), then exact product names. Nothing is picked automatically.
- `check_rephrase()` / `safe_rephrase()` implement the post-checks of `services/oma_kb/prompt_penjelasan_ai.md` with the
  `to_text(card)` fallback. They are not connected to any LLM.
Credits and licences: [CREDITS.md](CREDITS.md).

## Phase 1: audit your data (read-only)
Put source files in `data/raw/` (never modified), then:
```
python -m data_pipeline.audit --csv data/raw/yourfile.csv
python -m data_pipeline.audit --pg <postgres-url>   # after restoring the dump into a local PostgreSQL
```
This writes `data/processed/AUDIT.md`. Use it to define the column mapping for
`data_pipeline.csv_importer.import_medicines_csv`. All imported records are `unverified`.

## Known limitations
- Medicine name, in order of preference: (1) the package detector, which knows 14 Indonesian over-the-counter boxed packs (not blister strips); (2) one of those brands found in the label text, tolerating small OCR errors; (3) the largest text on the label. Each is marked Unverified or Needs review, with its source.
- The detector was tested on 43 photos from the same dataset as its training photos. Accuracy on other cameras, lighting and package versions is unmeasured.
- Active ingredients are read only from composition lines that show evidence of being one (a USP/BP mark, a salt name such as "maleate", or a cue such as "contains" / "mengandung"). Other layouts give no ingredient.
- Small photos are enlarged for OCR. This makes scans slower: about 15-70 s on this low-memory test machine, and up to 2 minutes for the first scan after a server start.
- BPOM numbers are read from labels but never verified (no verified dataset or official source yet; shown as "Pending").
- The reference data is a third-party copy of the BPOM register (snapshot 2026-09-07), not a live official source. Check each NIE at cekbpom.pom.go.id.
- Plain-language explanations are drafts awaiting pharmacist review; 85% of OTC products have a complete card, only 23% of prescription (obat keras) products.
- DDInter misses whole drug classes (many CNS and cardiovascular pairs). An empty interaction list means "no data", never "safe".
- DDInter and SIDER are CC BY-NC-SA 4.0 (non-commercial) and need visible in-app attribution before any public release. See [CREDITS.md](CREDITS.md).
- No AI explanations, text-to-speech or RAG yet.
- OCR accuracy on real packaging photos is unmeasured (QA used synthetic labels). Glare, curved foil and small print will be harder.
- The interface is English, while some backend messages (expiry status, OCR warnings) are Indonesian.

## Design rules enforced in code
- Matching never auto-confirms identity (`requires_confirmation` is always true).
- Expiry: an unreadable date is `unknown`, never valid; month-only dates mean end of month.
- Explanations are rejected unless each section cites existing sources and every dose/quantity appears in the cited evidence.
- Nothing is presented as "Verified". OCR output is Unverified, BPOM is Pending, corpus matches are Needs review.
- Untrusted text (OCR, database) is stripped of HTML and escaped before it is rendered.
