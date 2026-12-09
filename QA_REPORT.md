# OMA QA Report

Latest session: 2026-11-25. Part A = web app browser QA (real Microsoft Edge via Playwright). Part B = earlier service-layer QA.
Evidence: `qa_evidence/` (screenshots + `results.json`), test script `tests/e2e/qa_browser.py`. Synthetic label images only (invented product).

## Part A - Web application (Streamlit, "OMA Liquid Glass")

### 1. Overview
Five pages (home, scan, results, database, about) on top of the existing OCR/parser/DB services. Nothing is shown as "Verified":
OCR fields are Unverified, BPOM numbers Pending, corpus matches Needs review.

### 2. Environment
Windows 11, project `.venv`, Python 3.13, streamlit 1.67.0, playwright 1.65.2 driving the system Edge (Chromium download not used),
opencv-python-headless 5.1.0, easyocr 1.7.2. Source DB: PostgreSQL, accessed read-only (session forced read-only, statement timeout).
The browser run was executed both headless and visible (Edge window) - both all-pass.

### 3. Results (final run: 48/48 passed; unit suite 41 passed)
| Category | Total Tests | Passed | Failed |
|----------|-------------|--------|--------|
| UI/UX (nav, 5 pages, responsive 820/390 px, console, empty states) | 21 | 21 | 0 |
| Functional (OCR scan, rotate, blank, DB search/detail, states) | 19 | 19 | 0 |
| Backend/API | 0 | - | - (no HTTP API; Streamlit calls services directly) |
| Database (via UI: search, no-result, 1-char, detail) | included in Functional | | |
| Security (file type, fake/corrupt/bomb image, XSS, SQLi) | 6 | 6 | 0 |
| Performance | 2 | 2 | 0 |

Highlights: valid label -> strength 500 mg, expiry 31 Mar 2027, batch AB1234, BPOM DBL1234567890A1 shown as Pending, OCR confidence 84%;
90-degree rotated label recovered with an auto-rotate notice; blank image -> warning, no fabricated fields; GIF/PDF rejected by uploader;
text-as-PNG, corrupt PNG and a 20000x20000 decompression bomb rejected with friendly messages; XSS payload in search produced no dialog/injected element;
no horizontal overflow at 820 px and 390 px; no JS console errors.

### Design update (2nd reference: sky / glass top bar)
The UI was restyled to a full-bleed sky background (clouds generated with an SVG filter, since no photo asset exists), translucent glass top bar with uppercase links and a white
"Scan medicine" button, serif headline with italic first word, a working pill search (opens the Medicine Database), and laurel-style badges carrying OMA's own honest claims
(the reference's offer and Forbes/Fast Company awards were not copied: they are third-party claims). Working pages get a darker overlay for text contrast.
Browser suite re-run on the new design: all checks pass in visible Edge. Test fixes: waits for rerun completion instead of fixed sleeps (Streamlit reruns are slow on a memory-starved machine).

### Package detector (2026-12-08)
Trained YOLO26n detector (`models/medicine_detector.pt`, 14 classes) wired into the scan. Model metrics on the dataset's
held-out splits: validation mAP50 0.965 / mAP50-95 0.796; test mAP50 0.989 / mAP50-95 0.796. At the app threshold (0.5) on
the 37 single-package test photos, run on CPU through `detection_service`: 34 named correctly, 3 not recognised, 0 wrong
(median 70 ms per image; model load about 22 s on first scan). At lower thresholds the 3 misses include one wrong brand
(Ultraflu read as Panadol Paracetamol at 0.35), which is why 0.5 is used.
Browser run (visible Edge): 40/40 passed, including "text-only synthetic label: no package name invented" and
"held-out Paramex photo: named Paramex (92%), marked Unverified". 11 database checks were SKIPPED (not passed): the
medicine database at its remote host is not reachable from this machine (TCP 5432 times out; ports 22/80/443 answer).
Limits: all test photos come from the same dataset as the training photos; real-world accuracy is unmeasured.

### Real user photos (2026-12-08)
Two user photos returned no name. BUG-011: detector cannot recognise blister strips (training data has boxed packs only) -
not fixable without strip photos; mitigated by reading the brand from the label text. BUG-012: small photo (515x388) never
enlarged, OCR read "adol" - fixed (enlarge to 2000 px). BUG-013: strength "10 ml" taken from dosing text - fixed.
BUG-014: no ingredient extraction - added. BUG-015 (found while fixing): auto-rotate replaced a correct short upright read
with rotated noise - fixed. BUG-016 (regression caught by the browser suite): enlarged sideways label skipped rotation -
fixed. After the fixes, in the real UI: strip photo -> "Panadol" (from label text, Unverified); syrup label -> "Coldcough"
(largest text, Needs review), 3 ingredients with 7.5 mg / 2 mg / 15 mg, dosage form sirup. Unit tests 66 pass; browser
suite 40/40, 11 DB checks skipped. Scan latency rose (16 s -> 48 s for the first synthetic scan in the suite; 118 s for a
cold first scan of the strip photo) because images are enlarged and rotations are tried on weak reads.

### 4. Bugs found in this session
| ID | Severity | Description | Status |
|----|----------|-------------|--------|
| BUG-006 | High | `app/pages/` was auto-run by Streamlit as legacy pages, bypassing the shell (no CSS/nav, raw sidebar). Renamed to `app/views/`. | Fixed |
| BUG-007 | High | Scan errors were swallowed by a blanket `except` (and `st.switch_page` sat inside the `try`), hiding a real failure. Now logged server-side; page switch moved outside `try`. | Fixed |
| BUG-008 | Medium | Corrupt image crashed the Scan preview (`st.image`). Now header-checked and shown as a friendly error. | Fixed |
| BUG-009 | Medium | Corpus sections are stored as JSON arrays of HTML strings; record text showed `["`, `","` fragments. `html_to_text` now unpacks JSON lists (regression test + browser check). | Fixed |
| BUG-010 | Low | Heading anchor-link icon beside record titles. Hidden via CSS. | Fixed |
| BUG-003 | Medium | Rotated photos gave garbage. Auto-rotation (90/180/270, best read kept) added; verified on real OCR. | Fixed |
| ENV-1 | - | During testing C: reached 0 bytes free: Windows could not extend the pagefile, EasyOCR failed with "not enough memory" inside the server. Not an OMA bug; resolved after space was freed. | Environment |

Two early test failures were test mistakes, not app bugs (fixed-delay navigation check; BPOM expectation on a label that had no BPOM number).

Flaky run (2026-11-25): after a server restart, one full browser run finished 47/48. The failing check was "No JS errors in console" with
`net::ERR_SOCKET_NOT_CONNECTED` (no URL in the message; server log showed no error). An immediate re-run passed 48/48 and the error did not recur.
Cause not confirmed; most likely a dropped connection during the first scan, which loads the OCR model on this low-memory machine. The console check now
records the URL of failing requests so a recurrence can be traced. Treat as an unresolved, non-reproduced intermittent issue, not as fixed.

### 5. Remaining issues / limitations
- Medicine name comes only from the package detector (14 packages); other medicines show "Not detected". Active ingredient is not extracted. Corpus candidates come from exact name match only.
- BPOM verification unavailable (no verified data/official source). Registry check stays Pending.
- No AI explanations, RAG, text-to-speech (not implemented). Camera capture is provided via Streamlit but was not exercised in automation.
- OCR accuracy on real packaging (glare, curved foil, small print) is unmeasured; only synthetic clean/blurred/dark/noisy/rotated images were used.
- Scan latency: 13-47 s on this low-memory machine (first scan loads the OCR model); a warm, unconstrained server should be much faster. Not benchmarked under normal memory.
- UI chrome is English; backend messages (expiry status, OCR warnings) are Indonesian - mixed language.
- Expiry status is computed against the server's date, not a user-confirmed date (stated on the Results page).
- Corpus data quality: 1 row with empty name, ~215 duplicate-name groups, nearly all sections stored as JSON arrays; source NULL for most rows. Data not modified.
- Design vs reference: matched the palette/glass/pill/serif-watermark language; omitted the reference's bird photo, fake stats and "Resources" button (no function). Text is dark-on-light for contrast rather than white-on-blue.

### 6. Security findings
Upload: extension filter + magic-byte validation + 8 MB limit + 50 MP header-only dimension check. Corpus/OCR text is stripped of HTML and escaped before rendering; external links allowed only for http(s).
Search uses bound parameters and escaped LIKE wildcards; DB session is read-only. Credentials are not printed (`Settings.__repr__`, UI shows only "not reachable").
No authentication exists (single-user local app).

### 7. Regression
41 unit tests pass (parser, OCR service with stubs and real OpenCV, drug search on SQLite fixture, text safety). Full browser suite re-run after each fix.

### 8. Overall assessment
The app opens locally, all five pages work, real OCR results and real database records are displayed with honest status labels, and invalid input is handled safely.
It is a solid prototype, not production-ready: it needs real-photo accuracy testing, BPOM data, more memory headroom, and the explanation/TTS features that do not exist yet.
Phase 1 (Pharmasis audit) is NOT marked complete.

## Part B - Service-layer QA (earlier session, summary)
Found/fixed: BUG-001 (strength regex joined across OCR lines), BUG-002 (decompression bomb, 50 MP limit added). BUG-003 later fixed (above).
Open: BUG-004 (DB data quality, see above), BUG-005 (validator accepts JPEG magic + junk; caught later at decode).
Performance at the time: warm scan ~1.6 s, cold start ~13 s, 6000x2400 image 3.9 s, no growth over 5 repeated scans.
