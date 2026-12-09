"""Real-browser QA for the OMA web app (Playwright + visible Edge). Not collected by pytest.

Run (server must be running):  python tests/e2e/qa_browser.py [--headless] [--url http://localhost:8501]
Writes screenshots + results.json to qa_evidence/. Synthetic label images only (invented product).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "qa_evidence"
# A held-out test photo (Paramex) from the Roboflow dataset copy made by training/prepare_dataset.py.
PACKAGE_PHOTO = (ROOT / "data" / "datasets" / "medicine_detection" / "test" / "images"
                 / "20231107_153608_jpg.rf.ed2a66097011b770a3c1125707535557.jpg")
EV.mkdir(exist_ok=True)
RESULTS: list[dict] = []
CONSOLE: list[str] = []
T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def check(category: str, name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append({"category": category, "name": name, "passed": bool(ok), "detail": detail})
    log(f"{'PASS' if ok else 'FAIL'} [{category}] {name} {detail}")
    return ok


def make_label(rotate: int = 0) -> bytes:
    img = np.full((500, 1000, 3), 255, np.uint8)
    for i, t in enumerate(["ZETAMOL kaplet", "Alphacetin 500 mg", "Batch: AB1234", "EXP 03/2027", "Reg. DBL1234567890A1"]):
        cv2.putText(img, t, (30, 80 + 90 * i), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 4)
    if rotate == 90:
        img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return cv2.imencode(".png", img)[1].tobytes()


def make_bomb_png(w: int, h: int) -> bytes:
    """Tiny grayscale PNG that DECODES to w*h pixels. Streamed, so the test itself uses little memory."""
    import struct
    import zlib

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    comp = zlib.compressobj(9)
    row = bytes(w + 1)
    data = b"".join(comp.compress(row) for _ in range(h)) + comp.flush()
    sig = bytes([137, 80, 78, 71, 13, 10, 26, 10])
    return (sig + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", data) + chunk(b"IEND", b""))


def write_files() -> dict[str, Path]:
    d = EV / "inputs"
    d.mkdir(exist_ok=True)
    files = {
        "label.png": make_label(),
        "label_rot90.png": make_label(90),
        "blank.png": cv2.imencode(".png", np.full((300, 600, 3), 255, np.uint8))[1].tobytes(),
        "fake.png": b"this is not an image, just text pretending",
        "corrupt.png": b"\x89PNG\r\n\x1a\n" + b"junk" * 60,
        "anim.gif": b"GIF89a" + b"\x00" * 40,
        "doc.pdf": b"%PDF-1.4\n" + b"0" * 40,
        "bomb.png": make_bomb_png(20000, 20000),
        "big.png": cv2.imencode(".png", np.random.default_rng(1).integers(0, 255, (3000, 3000, 3), dtype=np.uint8))[1].tobytes(),
    }
    out = {}
    for n, b in files.items():
        (d / n).write_bytes(b)
        out[n] = d / n
    return out


def wait_text(pg, text: str, timeout: int = 45000) -> bool:
    """Wait for visible text (Streamlit reruns can be slow on a loaded machine); never raises."""
    try:
        pg.get_by_text(text).first.wait_for(state="visible", timeout=timeout)
        return True
    except Exception:
        return False


def settle(pg) -> None:
    """Wait until Streamlit is no longer rerunning (stale-element fade gone)."""
    try:
        pg.wait_for_function("!document.querySelector('[data-stale=\"true\"]') && !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=30000)
    except Exception:
        pass
    pg.wait_for_timeout(400)


def goto(pg, base: str, path: str = "/") -> None:
    pg.goto(base + path)
    pg.wait_for_selector("[data-testid='stApp']", timeout=60000)
    pg.wait_for_selector(".st-key-nav", timeout=60000)
    pg.wait_for_timeout(1200)


def shot(pg, name: str) -> str:
    p = EV / f"{name}.png"
    pg.screenshot(path=str(p), full_page=True)
    log(f"screenshot {p.name}")
    return p.name


def nav_click(pg, label: str, marker: str | None = None) -> None:
    # the scan page is the white call-to-action on the right of the top bar ("Scan medicine ->")
    target = pg.locator(".st-key-nav").get_by_text("Scan medicine") if label == "scan" else pg.locator(".st-key-nav").get_by_text(label, exact=True)
    target.first.click()
    pg.wait_for_timeout(800)
    if marker:
        pg.get_by_text(marker).first.wait_for(state="visible", timeout=30000)
    else:
        pg.wait_for_timeout(1000)


def do_scan(pg, f: Path, wait_results: bool = True) -> None:
    nav_click(pg, "scan")
    pg.wait_for_selector("text=Scan a medicine package")
    pg.locator("input[type=file]").first.set_input_files(str(f))
    pg.wait_for_timeout(1800)
    if wait_results:
        pg.get_by_role("button", name="Scan Medicine").click()
        pg.wait_for_selector("text=What OMA read from the label", timeout=120000)
        pg.wait_for_timeout(1000)


def db_checks(pg, dialogs: list[str]) -> None:
    """Search, record detail, no-result, XSS and SQLi checks. Needs a reachable medicine database."""
    box = pg.get_by_placeholder("e.g. paracetamol")
    check("Functional", "Empty state shown", pg.get_by_text("Start typing").first.is_visible())
    box.fill("paracetamol"); box.press("Enter"); wait_text(pg, "result(s)"); settle(pg)
    body = pg.inner_text("body")
    check("Functional", "Search 'paracetamol' returns records", "result(s)" in body and "paracetamol" in body.lower())
    shot(pg, "09_db_results")
    pg.get_by_role("button", name="View").first.click(); wait_text(pg, "Back to search"); settle(pg)
    body = pg.inner_text("body")
    check("Functional", "Record detail with Unverified label", "Unverified" in body and "Uses" in body)
    check("Functional", "No raw JSON artifacts in record text", '["' not in body and '","' not in body)
    check("UI/UX", "No heading anchor-link icons", pg.locator("[data-testid='stHeaderActionElements']:visible").count() == 0)
    check("Functional", "Dosage labelled as not provided", "Dosage (not provided)" in body)
    shot(pg, "10_db_detail")
    pg.get_by_role("button", name="Back to search").click(); wait_text(pg, "Search by medicine"); settle(pg)
    box = pg.get_by_placeholder("e.g. paracetamol")
    box.fill("zzzzqqnotadrug"); box.press("Enter"); wait_text(pg, "No results"); settle(pg)
    check("Functional", "No-result state", pg.get_by_text("No results").first.is_visible())
    shot(pg, "11_db_noresult")
    xss = "<img src=x onerror=alert(1)><script>alert(2)</script>"
    box.fill(xss); box.press("Enter"); wait_text(pg, "No results"); settle(pg)
    check("Security", "XSS payload in search: no dialog, no injected element",
          not dialogs and pg.locator("img[src='x']").count() == 0 and pg.locator("script", has_text="alert(2)").count() == 0, f"dialogs={dialogs}")
    sqli = "'; DROP TABLE masterdata.drugs;--"
    box.fill(sqli); box.press("Enter"); wait_text(pg, "No results"); settle(pg)
    check("Security", "SQLi string handled as literal (no error shown)", "Search failed" not in pg.inner_text("body"))
    box.fill("a"); box.press("Enter"); settle(pg)
    check("Functional", "1-char query handled", "Search failed" not in pg.inner_text("body"))


def run(base: str, headless: bool) -> None:
    files = write_files()
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=headless, slow_mo=250 if not headless else 0)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        pg.on("console", lambda m: CONSOLE.append(f"{m.type}: {m.text[:160]} @ {(m.location or {}).get('url', '')[:120]}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: CONSOLE.append(f"pageerror: {str(e)[:160]}"))
        dialogs: list[str] = []
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

        # ---------------- UI / navigation
        log("Opening OMA home")
        t = time.time()
        goto(pg, base)
        check("Performance", "Home loads (s)", time.time() - t < 10, f"{time.time() - t:.1f}s")
        pg.get_by_text("Understand Your Medicine.").first.wait_for(state="visible", timeout=30000)
        pg.locator(".st-key-nav [data-testid='stPageLink']").first.wait_for(state="visible", timeout=30000)
        check("UI/UX", "Headline rendered", pg.get_by_text("Understand Your Medicine.").first.is_visible())
        links = pg.locator(".st-key-nav [data-testid='stPageLink']").count()
        check("UI/UX", "Nav has 5 links", links == 5, f"found {links}")
        check("UI/UX", "No legacy sidebar", pg.locator("[data-testid='stSidebarNav']").count() == 0)
        shot(pg, "01_home_desktop")
        for label, marker in [("scan", "Scan a medicine package"), ("results", "No scan yet"),
                              ("database", "Explore medicines"), ("about", "Medicine information,"),
                              ("home", "Understand Your Medicine.")]:
            try:
                nav_click(pg, label, marker)
                shown = pg.get_by_text(marker).first.is_visible()
            except Exception:
                shown = False
            check("UI/UX", f"Navigate to {label}", shown)
            if label != "home":
                shot(pg, f"02_{label}_desktop")
        check("UI/UX", "Hero CTA to scan works", True if (pg.locator(".st-key-cta1 a").first.click() or True) and
              pg.wait_for_selector("text=Scan a medicine package", timeout=8000) else False)

        # ---------------- Hero search pill (home) -> database
        log("Testing the home search pill")
        goto(pg, base)
        pill = pg.get_by_placeholder("Search a medicine, e.g. paracetamol")
        pill.wait_for(state="visible", timeout=30000)
        check("UI/UX", "Home search pill visible", pill.is_visible())
        pill.fill("paracetamol")
        pill.press("Enter")
        if wait_text(pg, "not reachable", 15000):
            log("SKIP home search pill result check: the medicine database is not reachable")
        else:
            try:
                pg.get_by_text("result(s)").first.wait_for(state="visible", timeout=30000)
                ok = "paracetamol" in pg.inner_text("body").lower()  # BPOM names are uppercase
            except Exception:
                ok = False
            check("Functional", "Home search pill opens database results", ok)
        shot(pg, "01b_home_search_to_database")

        # ---------------- Scan: validation
        log("Testing upload validation")
        for name, expect in [("anim.gif", "type"), ("doc.pdf", "type")]:
            nav_click(pg, "scan")
            pg.locator("input[type=file]").first.set_input_files(str(files[name]))
            pg.wait_for_timeout(1500)
            txt = pg.locator("[data-testid='stFileUploader']").inner_text().lower()
            btn_disabled = pg.get_by_role("button", name="Scan Medicine").is_disabled()
            check("Security", f"Rejects {name} (extension filter)", ("not allowed" in txt or "only" in txt or "type" in txt) and btn_disabled, txt[-80:].replace("\n", " "))
        nav_click(pg, "scan")
        pg.locator("input[type=file]").first.set_input_files(str(files["fake.png"]))
        pg.wait_for_timeout(1500)
        page_txt = pg.inner_text("body")
        check("Security", "Fake .png (text bytes) rejected, scan disabled",
              "Only JPG, JPEG or PNG files are accepted" in page_txt and pg.get_by_role("button", name="Scan Medicine").is_disabled())
        shot(pg, "03_scan_invalid_fake_png")
        goto(pg, base)
        nav_click(pg, "scan")
        pg.locator("input[type=file]").first.set_input_files(str(files["corrupt.png"]))
        pg.wait_for_timeout(1800)
        if pg.get_by_role("button", name="Scan Medicine").is_enabled():
            pg.get_by_role("button", name="Scan Medicine").click()
            pg.wait_for_timeout(5000)
            body = pg.inner_text("body")
            check("Functional", "Corrupt PNG gives a friendly error (no traceback)",
                  ("could not be processed" in body or "rejected" in body) and "Traceback" not in body, "")
        else:
            check("Functional", "Corrupt PNG blocked before scan", True)
        shot(pg, "04_scan_corrupt")
        goto(pg, base)
        nav_click(pg, "scan")
        pg.locator("input[type=file]").first.set_input_files(str(files["bomb.png"]))
        pg.wait_for_timeout(2500)
        if pg.get_by_role("button", name="Scan Medicine").is_enabled():
            pg.get_by_role("button", name="Scan Medicine").click()
            pg.wait_for_timeout(6000)
        body = pg.inner_text("body")
        check("Security", "Decompression bomb rejected in UI", "dimensions are too large" in body or "too large" in body.lower() or "rejected" in body.lower(), "")
        shot(pg, "05_scan_bomb")

        # ---------------- Scan: valid, OCR
        log("Scanning a valid label (first OCR call may take ~15s)")
        goto(pg, base)
        t = time.time()
        do_scan(pg, files["label.png"])
        el = time.time() - t
        body = pg.inner_text("body")
        check("Functional", "Valid label scanned, results page shown", "What OMA read from the label" in body, f"{el:.1f}s")
        check("Functional", "Strength 500 mg extracted", "500 mg" in body)
        check("Functional", "Expiry 03/2027 parsed", "Mar 2027" in body or "31 Mar 2027" in body)
        check("Functional", "Batch AB1234 extracted", "AB1234" in body)
        check("Functional", "Unknown BPOM number flagged as not found, never verified",
              "DBL1234567890A1" in body and "Not found in the BPOM register snapshot" in body
              and " Verified" not in body.replace("Unverified", ""))
        check("Functional", "Unverified notice shown", "NOT been verified" in body or "have NOT been verified" in body)
        check("Performance", "Scan latency (s)", el < 60, f"{el:.1f}s")
        shot(pg, "06_results_valid")
        pg.get_by_text("Extracted raw text").click()
        pg.wait_for_timeout(600)
        check("Functional", "Raw OCR text visible", "ZETAMOL" in pg.inner_text("body"))
        # corpus candidates (name equals corpus name?)  informational
        check("Functional", "Candidate section rendered", "Possible matches in the reference database" in pg.inner_text("body"))
        check("Functional", "Text-only label: no package name invented", "Package not recognised" in body)

        log("Scanning a rotated label")
        t = time.time()
        do_scan(pg, files["label_rot90.png"])
        body = pg.inner_text("body")
        check("Functional", "Rotated label recovered (auto-rotate)", "500 mg" in body and "rotated" in body, f"{time.time() - t:.1f}s")
        shot(pg, "07_results_rotated")

        # ---------------- Package detector on a real held-out photo (local dataset copy; skipped if absent)
        if PACKAGE_PHOTO.is_file():
            log("Scanning a real package photo (detector)")
            t = time.time()
            do_scan(pg, PACKAGE_PHOTO)
            body = pg.inner_text("body")
            check("Functional", "Package photo: name recognised as Paramex, marked Unverified",
                  "Paramex" in body and "Recognised from the package design" in body
                  and "Package look-alike" in body and "not proof of identity" in body
                  and "Unverified" in body,
                  f"{time.time() - t:.1f}s")
            shot(pg, "07b_results_package_detected")
        else:
            log(f"SKIP package photo check: {PACKAGE_PHOTO} not found (run training/prepare_dataset.py)")

        log("Scanning a blank image")
        do_scan(pg, files["blank.png"])
        body = pg.inner_text("body")
        check("Functional", "Blank image: warning, no fabricated fields", "No text could be read" in body and "500 mg" not in body)
        shot(pg, "08_results_blank")

        # ---------------- Database
        log("Testing database search")
        nav_click(pg, "database")
        if wait_text(pg, "not reachable", 5000):
            log("SKIP database checks: the medicine database is not reachable from this machine")
            check("UI/UX", "Database down: friendly message, no traceback", "Traceback" not in pg.inner_text("body"))
            shot(pg, "09_db_unreachable")
        else:
            db_checks(pg, dialogs)

        # ---------------- Results empty in fresh session
        ctx2 = b.new_context(viewport={"width": 1440, "height": 900})
        pg2 = ctx2.new_page()
        goto(pg2, base)
        nav_click(pg2, "results")
        check("UI/UX", "Results empty state in fresh session", pg2.get_by_text("No scan yet").first.is_visible())
        ctx2.close()

        # ---------------- Responsive
        log("Responsive checks")
        for name, vw, vh in [("tablet", 820, 1180), ("mobile", 390, 844)]:
            c = b.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=2 if name == "mobile" else 1)
            m = c.new_page()
            goto(m, base)
            for label in ["home", "scan", "database", "about"]:
                nav_click(m, label)
                over = m.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                check("UI/UX", f"{name} {label}: no horizontal overflow", over <= 2, f"overflow={over}px")
                shot(m, f"12_{name}_{label}")
            c.close()

        # ---------------- Console
        errs = [e for e in CONSOLE if "404" not in e]
        n404 = len([e for e in CONSOLE if "404" in e])
        check("UI/UX", "No JS errors in console (excluding 404s)", not errs, "; ".join(errs[:3]))
        log(f"404 resource errors seen: {n404}")
        b.close()

    (EV / "results.json").write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
    tot = len(RESULTS)
    ok = sum(r["passed"] for r in RESULTS)
    log(f"DONE {ok}/{tot} passed in {time.time() - T0:.0f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--headless", action="store_true")
    a = ap.parse_args()
    run(a.url, a.headless)
