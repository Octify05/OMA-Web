# OMA (Obat Aman)

Medicine-label reader and plain-language Indonesian medicine information. Informational only; not medical advice.
Pharmasis is a reference only; OMA is an independent application.

**Status:** working prototype. OCR label scan + a read-only medicine database in a Streamlit web UI
(browser-tested, see [QA_REPORT.md](QA_REPORT.md)). The Phase 1 data audit is NOT complete.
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
```
This installs Streamlit, OpenCV (headless), EasyOCR (with PyTorch CPU), SQLAlchemy, pandas, rapidfuzz, pytest and
Playwright (Playwright is only needed for browser QA). It takes several minutes the first time.

### 5. Configure the environment
```
copy .env.example .env        # Windows
cp .env.example .env          # Linux / macOS
```
Open `.env` and set what you need. **Never commit `.env`** (it is git-ignored).

| Variable | Needed for | Notes |
|---|---|---|
| `OMA_SOURCE_DATABASE_URL` | Medicine Database page and name matching | Read-only PostgreSQL URL, e.g. `postgresql+psycopg://user:password@host:5432/dbname`. Alternatively set the Laravel-style `DB_CONNECTION`, `DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD`. |
| `OMA_MAX_UPLOAD_MB` | Scan page | Default 8 |
| `OMA_SQLITE_PATH` | Local app database | Default `data/processed/oma.sqlite` |
| `OMA_LLM_*` | Nothing yet | Reserved for future explanations. Leave empty. |

**No database access?** The app still runs. Scanning works, and the Medicine Database page shows a
"not reachable" message instead of results. The drug database is private, so you need to be given access to it.

### 6. Check the installation (optional but recommended)
```
python -m pytest -q
```
All tests should pass (41 at the time of writing).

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
3. Open **database** and search a medicine name (for example `paracetamol`).

---

## Troubleshooting
| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | The virtual environment is not active, or `pip install -r requirements.txt` did not finish. |
| Scan fails with "Something went wrong" | Check the terminal running Streamlit: the real error is logged there. The most common cause is low memory or low disk space (the OCR model needs about 2 GB RAM). Close other apps and retry. |
| Page shows no styling and a plain sidebar | Do not create a folder named `pages/` next to `app/main.py`. Streamlit would auto-run it as legacy pages and bypass the app shell. The views live in `app/views/`. |
| "The medicine database is not reachable" | `.env` has no valid `OMA_SOURCE_DATABASE_URL` / `DB_*` values, or the database is offline. |
| EasyOCR download hangs or fails | Check your internet connection and rerun. Models are cached in `~/.EasyOCR/model`. |
| `UnicodeEncodeError` in a Windows console | Set `PYTHONIOENCODING=utf-8` before running scripts. |

---

## Project layout
```
app/                 Streamlit UI: main.py (shell + navigation), views/ (5 pages), components/, styles/oma.css
services/            OCR (ocr_service), label parser, scan pipeline, drug search, expiry, matching, validators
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

## Phase 1: audit your data (read-only)
Put source files in `data/raw/` (never modified), then:
```
python -m data_pipeline.audit --csv data/raw/yourfile.csv
python -m data_pipeline.audit --pg <postgres-url>   # after restoring the dump into a local PostgreSQL
```
This writes `data/processed/AUDIT.md`. Use it to define the column mapping for
`data_pipeline.csv_importer.import_medicines_csv`. All imported records are `unverified`.

## Known limitations
- Medicine name and active ingredient are NOT extracted from labels. The Results page only lists database records whose name equals a word read from the label (text match, not identification).
- BPOM numbers are read from labels but never verified (no verified dataset or official source yet; shown as "Pending").
- The reference database is third-party, mostly US-oriented drug monographs. It is unverified and not an official Indonesian source.
- No AI explanations, text-to-speech or RAG yet.
- OCR accuracy on real packaging photos is unmeasured (QA used synthetic labels). Glare, curved foil and small print will be harder.
- The interface is English, while some backend messages (expiry status, OCR warnings) are Indonesian.

## Design rules enforced in code
- Matching never auto-confirms identity (`requires_confirmation` is always true).
- Expiry: an unreadable date is `unknown`, never valid; month-only dates mean end of month.
- Explanations are rejected unless each section cites existing sources and every dose/quantity appears in the cited evidence.
- Nothing is presented as "Verified". OCR output is Unverified, BPOM is Pending, corpus matches are Needs review.
- Untrusted text (OCR, database) is stripped of HTML and escaped before it is rendered.
