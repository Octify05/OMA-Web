"""
OMA – fetch the official FDA / EMA / NLM registries and convert them to CSV.

Run on your laptop (needs internet + Python 3.9+ with pandas and openpyxl):
    pip install pandas openpyxl requests
    python fetch_official_registries.py            # core registries (~300 MB download)
    python fetch_official_registries.py --labels   # + full openFDA drug labels (~1.5 GB)

Everything lands in data/oma/official/raw (original files) and data/oma/official/csv (OMA-ready tables),
git-ignored. Offline checks only: nothing from these registries is shown in the app.
OMA copy: run with the training environment (.venv-train), which has pandas, openpyxl and requests.
Re-run monthly: every source here is updated by its publisher at least monthly.
"""
import argparse, io, json, re, sys, time, zipfile
from pathlib import Path
import requests
import pandas as pd

HERE = Path(__file__).resolve().parents[1] / "data" / "oma" / "official"  # OMA: output folder, not next to the script
RAW, CSV = HERE / "raw", HERE / "csv"
RAW.mkdir(parents=True, exist_ok=True); CSV.mkdir(parents=True, exist_ok=True)
S = requests.Session()
S.headers["User-Agent"] = "OMA-dataset-builder/1.0 (student research project)"
MANIFEST = []

def get(url, dest=None, stream=False):
    for attempt in range(5):
        try:
            r = S.get(url, timeout=120, stream=stream, allow_redirects=True)
            if r.status_code == 429:  # OMA: EMA rate-limits; wait as asked (Retry-After) or back off longer
                wait = int(r.headers.get("Retry-After", "0") or 0) or 30 * (attempt + 1)
                print(f"  rate-limited, waiting {wait}s: {url}")
                time.sleep(min(wait, 300))
                continue
            r.raise_for_status()
            if dest:
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                MANIFEST.append({"url": url, "file": str(dest.relative_to(HERE)), "bytes": dest.stat().st_size,
                                 "fetched": time.strftime("%Y-%m-%d %H:%M")})
                print(f"  ok  {dest.name}  ({dest.stat().st_size/1e6:.1f} MB)")
            return r
        except Exception as e:
            print(f"  retry {attempt+1}/5 {url}: {e}")
            time.sleep(3 * (attempt + 1))
    print(f"  FAILED {url}")
    return None

def find_link(page_url, pattern):
    r = get(page_url)
    if not r: return None
    m = re.search(pattern, r.text, re.I)
    if not m: return None
    href = m.group(1)
    return href if href.startswith("http") else requests.compat.urljoin(page_url, href)

# ------------------------------------------------------------------ openFDA (FDA)
def openfda(with_labels=False):
    print("\n[openFDA] reading download index")
    idx = get("https://api.fda.gov/download.json")
    if not idx: return
    res = idx.json()["results"]
    wanted = {"drug/ndc": res["drug"]["ndc"], "drug/drugsfda": res["drug"]["drugsfda"],
              "drug/enforcement": res["drug"]["enforcement"], "other/nsde": res["other"]["nsde"]}
    if with_labels: wanted["drug/label"] = res["drug"]["label"]
    for key, meta in wanted.items():
        d = RAW / "openfda" / key.replace("/", "_"); d.mkdir(parents=True, exist_ok=True)
        for p in meta["partitions"]:
            get(p["file"], d / Path(p["file"]).name, stream=True)
    # flatten NDC -> one row per product
    rows = []
    for z in (RAW / "openfda/drug_ndc").glob("*.zip"):
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                for r in json.load(zf.open(n))["results"]:
                    rows.append({
                        "product_ndc": r.get("product_ndc"), "brand_name": r.get("brand_name"),
                        "generic_name": r.get("generic_name"), "dosage_form": r.get("dosage_form"),
                        "route": "|".join(r.get("route", [])), "marketing_category": r.get("marketing_category"),
                        "application_number": r.get("application_number"), "product_type": r.get("product_type"),
                        "labeler_name": r.get("labeler_name"), "dea_schedule": r.get("dea_schedule"),
                        "active_ingredients": " | ".join(f"{a.get('name')} {a.get('strength','')}".strip() for a in r.get("active_ingredients", [])),
                        "pharm_class": "|".join(r.get("pharm_class", [])),
                        "rxcui": "|".join(r.get("openfda", {}).get("rxcui", [])),
                        "unii": "|".join(r.get("openfda", {}).get("unii", [])),
                        "marketing_start_date": r.get("marketing_start_date"), "marketing_end_date": r.get("marketing_end_date"),
                        "listing_expiration_date": r.get("listing_expiration_date"),
                        "source": "openFDA NDC Directory"})
    if rows:
        pd.DataFrame(rows).to_csv(CSV / "us_fda_ndc_products.csv", index=False); print(f"  -> us_fda_ndc_products.csv ({len(rows)} rows)")
    # flatten Drugs@FDA -> approved products
    rows = []
    for z in (RAW / "openfda/drug_drugsfda").glob("*.zip"):
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                for app in json.load(zf.open(n))["results"]:
                    for p in app.get("products", []):
                        rows.append({
                            "application_number": app.get("application_number"), "sponsor_name": app.get("sponsor_name"),
                            "product_number": p.get("product_number"), "brand_name": p.get("brand_name"),
                            "active_ingredients": " | ".join(f"{a.get('name')} {a.get('strength','')}" for a in p.get("active_ingredients", [])),
                            "dosage_form": p.get("dosage_form"), "route": p.get("route"),
                            "marketing_status": p.get("marketing_status"), "te_code": p.get("te_code"),
                            "reference_drug": p.get("reference_drug"),
                            "rxcui": "|".join(app.get("openfda", {}).get("rxcui", [])),
                            "source": "openFDA Drugs@FDA"})
    if rows:
        pd.DataFrame(rows).to_csv(CSV / "us_fda_drugsfda_products.csv", index=False); print(f"  -> us_fda_drugsfda_products.csv ({len(rows)} rows)")
    # labels -> key clinical sections only (interactions, warnings, dosage, contraindications)
    if with_labels:
        keep = ["indications_and_usage", "dosage_and_administration", "contraindications", "warnings",
                "warnings_and_cautions", "boxed_warning", "drug_interactions", "adverse_reactions",
                "pregnancy", "pediatric_use", "geriatric_use", "overdosage"]
        out = CSV / "us_fda_label_sections.csv"; first = True
        for z in sorted((RAW / "openfda/drug_label").glob("*.zip")):
            rows = []
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    for r in json.load(zf.open(n))["results"]:
                        o = r.get("openfda", {})
                        row = {"set_id": r.get("set_id"), "effective_time": r.get("effective_time"),
                               "brand_name": "|".join(o.get("brand_name", [])), "generic_name": "|".join(o.get("generic_name", [])),
                               "rxcui": "|".join(o.get("rxcui", [])), "product_type": "|".join(o.get("product_type", []))}
                        for k in keep: row[k] = " ".join(r.get(k, []))[:20000]
                        row["source"] = "openFDA drug label (SPL)"; rows.append(row)
            pd.DataFrame(rows).to_csv(out, index=False, mode="w" if first else "a", header=first); first = False
            print(f"  -> labels from {z.name}: {len(rows)}")

# ------------------------------------------------------------------ Orange Book (FDA)
def orange_book():
    print("\n[FDA Orange Book]")
    page = "https://www.fda.gov/drugs/drug-approvals-and-databases/orange-book-data-files"
    url = find_link(page, r'href="([^"]+)"[^>]*>\s*Orange Book Data Files') or "https://www.fda.gov/media/76860/download"
    d = RAW / "orange_book"; d.mkdir(exist_ok=True)
    r = get(url, d / "orange_book.zip", stream=True)
    if not r: return
    with zipfile.ZipFile(d / "orange_book.zip") as zf:
        for n in zf.namelist():
            if n.lower().endswith(".txt"):
                df = pd.read_csv(zf.open(n), sep="~", dtype=str, encoding="latin-1")
                df["source"] = "FDA Orange Book"
                df.to_csv(CSV / f"us_orange_book_{Path(n).stem.lower()}.csv", index=False)
                print(f"  -> us_orange_book_{Path(n).stem.lower()}.csv ({len(df)} rows)")

# ------------------------------------------------------------------ EMA
def ema():
    print("\n[EMA]")
    d = RAW / "ema"; d.mkdir(exist_ok=True)
    tables = {  # EMA 'Download medicine data' tables (Excel, refreshed nightly)
        "medicines": "https://www.ema.europa.eu/en/media/64383",
        "post_authorisation": "https://www.ema.europa.eu/en/media/64387",
        "referrals": "https://www.ema.europa.eu/en/media/64389",
        "dhpc_safety_letters": "https://www.ema.europa.eu/en/media/64381",
        "shortages": "https://www.ema.europa.eu/en/media/64390",
        "psusa": "https://www.ema.europa.eu/en/media/64388",
        "herbal": "https://www.ema.europa.eu/en/media/64382",
        "orphan_designations": "https://www.ema.europa.eu/en/media/64385",
    }
    for name, url in tables.items():
        f = d / f"ema_{name}.xlsx"
        if get(url, f, stream=True):
            try:
                raw = pd.read_excel(f, header=None)
                hdr = raw.index[raw.notna().sum(axis=1) >= 5][0]  # EMA sheets start with a few title rows
                df = pd.read_excel(f, header=hdr); df["source"] = f"EMA {name} table"
                df.to_csv(CSV / f"eu_ema_{name}.csv", index=False); print(f"  -> eu_ema_{name}.csv ({len(df)} rows)")
            except Exception as e:
                print(f"  could not parse {f.name}: {e}")
    # Article 57: every medicine authorised in the EEA (central + national)
    art57 = find_link("https://www.ema.europa.eu/en/human-regulatory-overview/post-authorisation/data-medicines-iso-idmp-standards-post-authorisation/public-data-article-57-database",
                      r'href="([^"]+article-57-product-data[^"]*\.xlsx)"') or \
            "https://www.ema.europa.eu/en/documents/other/article-57-product-data_en.xlsx"
    f = d / "ema_article57_all_eea_medicines.xlsx"
    if get(art57, f, stream=True):
        try:
            raw = pd.read_excel(f, header=None)
            hdr = raw.index[raw.notna().sum(axis=1) >= 5][0]
            df = pd.read_excel(f, header=hdr); df["source"] = "EMA Article 57 database (all EEA-authorised medicines)"
            df.to_csv(CSV / "eu_ema_article57_products.csv", index=False); print(f"  -> eu_ema_article57_products.csv ({len(df)} rows)")
        except Exception as e:
            print(f"  could not parse Article 57: {e}")

# ------------------------------------------------------------------ NLM RxNorm (no-licence subset)
def rxnorm():
    print("\n[NLM RxNorm Current Prescribable Content]")
    url = find_link("https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html",
                    r'href="([^"]+RxNorm_full_prescribe_[0-9]+\.zip)"')
    if not url: print("  could not find link"); return
    d = RAW / "rxnorm"; d.mkdir(exist_ok=True)
    if get(url, d / Path(url).name, stream=True):
        with zipfile.ZipFile(d / Path(url).name) as zf:
            cols = ["RXCUI","LAT","TS","LUI","STT","SUI","ISPREF","RXAUI","SAUI","SCUI","SDUI","SAB","TTY","CODE","STR","SRL","SUPPRESS","CVF",""]
            n = [x for x in zf.namelist() if x.endswith("RXNCONSO.RRF")][0]
            df = pd.read_csv(zf.open(n), sep="|", names=cols, dtype=str, quoting=3)
            df = df[df.SAB == "RXNORM"][["RXCUI", "TTY", "STR"]]; df["source"] = "RxNorm Current Prescribable Content"
            df.to_csv(CSV / "ref_rxnorm_prescribable_concepts.csv", index=False); print(f"  -> ref_rxnorm_prescribable_concepts.csv ({len(df)} rows)")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--labels", action="store_true")
    ap.add_argument("--only", nargs="+", choices=["openfda", "orange_book", "ema", "rxnorm"],  # OMA: rerun some steps
                    help="run only these steps")
    a = ap.parse_args()
    steps = {"openfda": lambda: openfda(a.labels), "orange_book": orange_book, "ema": ema, "rxnorm": rxnorm}
    for step in (steps[s] for s in (a.only or steps)):
        try: step()
        except Exception as e: print("  step failed:", e)
    json.dump(MANIFEST, open(HERE / "download_manifest.json", "w"), indent=2)
    print("\nDone. Tables are in", CSV)
