"""Offline data checks for the pharmacist review. Writes training/data_checks.md (+ detail CSVs in training/data_checks/).

    python training/data_checks.py

Nothing here is shown in the app. SIDER, WHO ATC, Alodokter, FDA and EMA data only feed this report.
The explanation texts (kb_penjelasan.py) are drafts; this script never edits them, it only lists hints.
Comparisons between Indonesian card text and English reference terms go through the small keyword tables below.
Anything a table cannot map is reported as "not checked", never as a match.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.medicine_data import DATA_DIR, YOLO_MAP, MedicineData, normalize_nie  # noqa: E402
from services.oma_kb.kb_penjelasan import KB, lookup  # noqa: E402

OUT_MD = ROOT / "training" / "data_checks.md"
OUT_DIR = ROOT / "training" / "data_checks"
META = ROOT / "data" / "oma_meta"
OFFICIAL_CSV = DATA_DIR / "official" / "csv"
OFFICIAL_DB = DATA_DIR / "official_registries.sqlite"
BUILD_DATE = date(2026, 12, 8)

# ---- keyword tables (Indonesian card wording -> English reference terms, lower-case substrings)
SIDE_EFFECT_TERMS = {
    "mual": ["nausea"], "muntah": ["vomiting"], "diare": ["diarrhoea", "diarrhea"],
    "mengantuk": ["somnolence", "sedation", "drowsiness"], "pusing": ["dizziness", "vertigo"],
    "sakit kepala": ["headache"], "sembelit": ["constipation"], "mulut kering": ["dry mouth"],
    "jantung berdebar": ["palpitations", "tachycardia"], "gelisah": ["restlessness", "agitation", "nervousness", "anxiety"],
    "sulit tidur": ["insomnia"], "ruam": ["rash"], "kembung": ["flatulence", "abdominal distension"],
    "kram perut": ["abdominal cramp", "abdominal pain"],
    "perut perih": ["abdominal pain", "dyspepsia", "abdominal discomfort", "epigastric"],
    "batuk kering": ["cough"], "pergelangan kaki": ["oedema", "edema"],
    "gula darah terlalu rendah": ["hypoglycaemia", "hypoglycemia"], "nyeri otot": ["myalgia"],
    "rasa logam": ["dysgeusia", "taste"], "wajah terasa panas": ["flushing"],
    "kulit kering": ["dry skin", "skin exfoliation"], "nafsu makan naik": ["increased appetite", "appetite increased"],
    "pandangan": ["vision blurred"], "mata terasa perih": ["eye irritation", "eye pain"],
    "hidung terasa kering": ["nasal dryness", "nasal discomfort"],
    "di tempat yang dioles": ["application site", "pruritus", "erythema", "burning"],
    "feses berwarna hitam": ["faeces discoloured", "feces discolored"],
    "urine berwarna": ["chromaturia", "urine discolouration", "urine abnormal"],
    "mulut terasa iritasi": ["stomatitis", "oral discomfort", "glossitis"],
    "anus": ["anorectal discomfort", "anal discomfort", "proctalgia"],
}
INDICATION_TERMS = {
    "demam": ["pyrexia", "fever"],
    "nyeri": ["pain", "headache", "migraine", "arthralgia", "dysmenorrh", "toothache", "myalgia"],
    "sakit kepala": ["headache", "migraine"], "radang sendi": ["arthritis"], "osteoartritis": ["osteoarthritis"],
    "alergi": ["allerg", "rhinitis", "hypersensitivity", "urticaria"], "biduran": ["urticaria"],
    "batuk": ["cough"], "dahak": ["sputum", "cough", "bronchitis", "respiratory"],
    "hidung tersumbat": ["nasal congestion", "rhinitis", "sinusitis"],
    "mual": ["nausea"], "muntah": ["vomiting"], "mabuk perjalanan": ["motion sickness"],
    "ulu hati": ["dyspepsia", "heartburn", "hyperacidity", "gastrooesophageal", "reflux"],
    "maag": ["dyspepsia", "gastritis", "hyperacidity", "ulcer"], "asam lambung": ["reflux", "gastrooesophageal", "hyperacidity"],
    "tukak": ["ulcer"], "kembung": ["flatulence", "bloating", "abdominal distension"],
    "diare": ["diarrh"], "sembelit": ["constipation"], "anemia": ["anaemia", "anemia"],
    "jamur": ["fungal", "tinea", "candid", "mycos"], "infeksi bakteri": ["infection"],
    "tekanan darah tinggi": ["hypertension"], "diabetes": ["diabetes"],
    "kolesterol": ["hypercholesterol", "hyperlipid", "dyslipid"], "asam urat": ["gout", "hyperuric"],
    "cacing": ["helminth", "ascari", "enterobi", "worm", "nematod", "hookworm"],
    "kudis": ["scabies"], "kutu rambut": ["lice", "pediculosis"], "peradangan": ["inflammation", "inflammatory"],
    "jerawat": ["acne"], "kutil": ["wart"], "mata kering": ["dry eye", "keratoconjunctivitis sicca"],
    "mata merah": ["conjunctiv", "eye irritation", "ocular hyperaemia"], "sariawan": ["stomatitis"],
    "tenggorokan": ["pharyngitis", "sore throat"], "wasir": ["haemorrhoid", "hemorrhoid"], "angina": ["angina"],
    "nyeri dada": ["angina", "chest pain"],
}
ATC_BY_CLASS = {  # card class label (substring) -> WHO ATC prefixes that fit it
    "pereda nyeri": ["N02", "M01", "M02"], "oains": ["M01", "M02", "N02"], "salisilat": ["N02BA", "B01AC"],
    "antihistamin": ["R06"], "dekongestan": ["R01", "R05"], "pereda batuk": ["R05"], "pengencer dahak": ["R05"],
    "akar manis": ["R05"], "antasida": ["A02"], "pompa asam": ["A02"], "asam lambung": ["A02"],
    "antikembung": ["A03"], "antimual": ["A03F", "A04"], "antimabuk": ["A04", "R06"], "antidiare": ["A07"],
    "pencahar": ["A06"], "pelunak feses": ["A06"], "enzim pencernaan": ["A09"], "vitamin": ["A11", "B03"],
    "asam folat": ["B03"], "zat besi": ["B03"], "mineral zinc": ["A12"], "kalsium": ["A12", "A02"],
    "garam kalium": ["A12", "B05"], "gula": ["B05", "V06"], "antibiotik": ["J01", "P01"], "antiparasit": ["P01", "P03"],
    "antijamur": ["D01", "J02", "G01", "A01"], "obat cacing": ["P02"], "antiseptik": ["D08", "R02", "A01"],
    "kortikosteroid": ["H02", "D07", "S01", "R01"], "darah tinggi": ["C"], "obat diabetes": ["A10"],
    "kolesterol": ["C10"], "asam urat": ["M04"], "air mata buatan": ["S01"], "tetes mata": ["S01"],
    "antimemar": ["C05", "B01"], "pelindung kulit": ["D02"], "pengelupas kulit": ["D01", "D10", "D11"],
    "astringen": ["C05", "D"], "stimulan": ["N06B"], "pelembap": ["D02", "A06"],
}
DOSE_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|ml|mL|tablet|kaplet|kapsul|kali|x|tetes|sendok|IU|unit)\b", re.I)


def keys_in(text: str, table: dict[str, list[str]]) -> list[str]:
    """Keywords present in `text`. Negated phrases ('tanpa demam') are ignored, and a longer keyword
    consumes its words so 'nyeri dada' does not also count as 'nyeri'."""
    t = re.sub(r"\btanpa \w+", " ", (text or "").lower())
    found = []
    for k in sorted(table, key=len, reverse=True):
        if k in t:
            found.append(k)
            t = t.replace(k, " ")
    return [k for k in table if k in found]


def strip_doses(text: str) -> str:
    return DOSE_RE.sub(" ", text or "")


# ---- reference lookups
def kb_names(con) -> dict[str, dict]:
    """KB key -> its names (KB key, crosswalk norms, USAN / RxNorm names) and ATC codes, via the crosswalk."""
    out = {k: {"names": {k.lower()}, "atc": set()} for k in KB}
    for norm, usan, rx, atc in con.execute(
            "SELECT bahan_aktif_norm, nama_internasional_usan, rxnorm_name, atc_code FROM ref_ingredient_crosswalk"):
        key, _ = lookup(norm or "")
        if key in out:
            out[key]["names"] |= {x.lower() for x in (norm, usan, rx) if x}
            out[key]["atc"] |= {a for a in (atc or "").split("|") if a}
    return out


def sider_terms(path: Path, name_col: str, term_cols: list[str]) -> dict[str, set[str]]:
    df = pd.read_csv(path, usecols=[name_col] + term_cols, dtype=str)
    out: dict[str, set[str]] = defaultdict(set)
    for row in df.itertuples(index=False):
        name = str(row[0]).lower()
        out[name] |= {str(x).lower() for x in row[1:] if isinstance(x, str)}
    return out


def match_drug(names: set[str], index: dict[str, set[str]]) -> tuple[str | None, set[str]]:
    for n in sorted(names):
        if n in index:
            return n, index[n]
    return None, set()


# ---- checks
def check_side_effects(names) -> tuple[list[dict], Counter]:
    idx = sider_terms(DATA_DIR / "safety_side_effects_sider.csv", "drugbank_name", ["side_effect_name"])
    rows, c = [], Counter()
    for key, e in KB.items():
        drug, terms = match_drug(names[key]["names"], idx)
        for phrase in e["r"]:
            ks = keys_in(phrase, SIDE_EFFECT_TERMS)
            if drug is None:
                result = "not checked (ingredient not in SIDER)"
            elif not ks:
                result = "not checked (no keyword mapping)"
            elif any(t in term for k in ks for t in SIDE_EFFECT_TERMS[k] for term in terms):
                result = "found in SIDER"
            else:
                result = "NOT in SIDER (review hint)"
            c[result] += 1
            rows.append({"ingredient": key, "sider_drug": drug or "", "card_reaction": phrase, "result": result})
    return rows, c


def check_indications(names) -> tuple[list[dict], Counter]:
    idx = sider_terms(DATA_DIR / "ref_indications_sider.csv", "drugbank_name", ["meddra_name", "concept_name"])
    rows, c = [], Counter()
    for key, e in KB.items():
        drug, terms = match_drug(names[key]["names"], idx)
        ks = keys_in(e["u"], INDICATION_TERMS)
        if drug is None:
            res, missing = "not checked (ingredient not in SIDER)", []
        elif not ks:
            res, missing = "not checked (no keyword mapping)", []
        else:
            missing = [k for k in ks if not any(t in term for t in INDICATION_TERMS[k] for term in terms)]
            res = "NOT all in SIDER (review hint)" if missing else "all found in SIDER"
        c[res] += 1
        rows.append({"ingredient": key, "sider_drug": drug or "", "card_keywords": ", ".join(ks),
                     "not_in_sider": ", ".join(missing), "result": res})
    return rows, c


def check_atc(names) -> tuple[list[dict], Counter]:
    rows, c = [], Counter()
    for key, e in KB.items():
        label = e["k"].lower()
        allowed = sorted({p for k, ps in ATC_BY_CLASS.items() if k in label for p in ps})
        codes = sorted(names[key]["atc"])
        if not allowed:
            res = "not checked (class label not mapped)"
        elif not codes:
            res = "not checked (no ATC code)"
        elif any(code.startswith(p) for code in codes for p in allowed):
            res = "fits ATC group"
        else:
            res = "DOES NOT fit ATC group (review hint)"
        c[res] += 1
        rows.append({"ingredient": key, "class_label": e["k"], "expected_atc": " ".join(allowed),
                     "atc_codes": " ".join(codes), "result": res})
    return rows, c


def check_alodokter(data: MedicineData) -> tuple[list[dict], Counter]:
    """Alodokter indication keywords vs our card's keywords, for products whose name matches BPOM exactly.
    Dose text is removed first; no Alodokter text is copied into the report."""
    df = pd.read_csv(DATA_DIR / "id_alodokter_drug_info_flagged.csv", dtype=str).drop(
        columns=["Dosis dan Aturan Pakai Obat"])
    rows, c = [], Counter()
    for r in df.itertuples(index=False):
        if str(r.ada_di_bpom_nama_persis).lower() != "true":
            c["not checked (name not in BPOM)"] += 1
            continue
        alo_text = strip_doses(f"{r[1]} {r[5]}")  # Deskripsi Obat + Penyakit sesuai dengan obat
        prods = data.by_exact_names([str(r[0])], per_name=1)
        card = data.explain(prods[0].nie, today=BUILD_DATE) if prods else {}
        if not card.get("isi"):
            c["not checked (no card explanation)"] += 1
            continue
        card_text = " ".join([card.get("ringkasan") or ""] + [i["untuk_apa"] for i in card["isi"]])
        a, b = set(keys_in(alo_text, INDICATION_TERMS)), set(keys_in(card_text, INDICATION_TERMS))
        if not a or not b:
            res = "not checked (no keyword mapping)"
        elif a & b:
            res = "agrees (shared keyword)"
        else:
            res = "DISAGREES (review hint)"
        c[res] += 1
        rows.append({"alodokter_name": r[0], "nie": card["nie"], "bpom_name": card["nama"],
                     "alodokter_keywords": ", ".join(sorted(a)), "card_keywords": ", ".join(sorted(b)), "result": res})
    return rows, c


def check_integrity(data: MedicineData) -> dict[str, int]:
    """Counts of problems found by the same checks the tests run (tests/test_data_integrity.py)."""
    stats = json.loads((META / "_build_stats.json").read_text(encoding="utf-8"))
    n_diff = 0
    cards = DATA_DIR / "id_kartu_penjelasan_obat.jsonl"
    if cards.is_file():
        for line in cards.open(encoding="utf-8"):
            want = json.loads(line)
            n_diff += want != data.explain(want["nie"], today=BUILD_DATE)
    yolo = [normalize_nie(r["nie"]) for r in csv.DictReader(YOLO_MAP.open(encoding="utf-8"))]
    return {"register rows vs build stats (differences)": int(data.count() != stats["bpom_unique_nie"]),
            "stored cards that differ from live cards": n_diff,
            "YOLO hint NIEs missing from the register": sum(data.product(n) is None for n in yolo)}


def unmapped(con) -> dict[str, list[str]]:
    out = {}
    for col, key in (("rxnorm_rxcui", "RxNorm"), ("atc_code", "ATC"), ("ddinter_id", "DDInter")):
        out[key] = [r[0] for r in con.execute(f"SELECT bahan_aktif_norm FROM id_bpom_obat_bahan_aktif "
                                              f"GROUP BY 1 HAVING count({col}) = 0 ORDER BY 1")]
    return out


# ---- official registries (FDA / EMA / RxNorm), offline only
def load_official() -> list[str]:
    """Load data/oma/official/csv/*.csv into data/oma/official_registries.sqlite (rebuilt each run)."""
    files = sorted(OFFICIAL_CSV.glob("*.csv")) if OFFICIAL_CSV.is_dir() else []
    if not files:
        return []
    part = OFFICIAL_DB.with_name(OFFICIAL_DB.name + ".part")
    part.unlink(missing_ok=True)
    con = sqlite3.connect(part)
    for f in files:
        pd.read_csv(f, dtype=str, low_memory=False).to_sql(f.stem, con, index=False)
    con.commit(); con.close()
    part.replace(OFFICIAL_DB)
    return [f.stem for f in files]


def _name_prefixes(values) -> set[str]:
    """Every leading word sequence of every ingredient component: 'chlorpheniramine maleate 4 mg/1' gives
    'chlorpheniramine' and 'chlorpheniramine maleate'. An ingredient matches when its name is one of them."""
    out: set[str] = set()
    for v in values:
        for comp in re.split(r"[|;,/]| and |\+", str(v or "").lower()):
            words = re.sub(r"\s\d.*$", "", comp).replace("(", " ").replace(")", " ").split()
            out.update(" ".join(words[:k]) for k in range(1, len(words) + 1))
    return out


def check_official(con_main) -> tuple[list[dict], Counter, list[str]]:
    tables = load_official()
    if not tables:
        return [], Counter(), []
    off = sqlite3.connect(OFFICIAL_DB)

    def col_values(table, wanted):
        if table not in tables:
            return []
        have = [r[1] for r in off.execute(f'PRAGMA table_info("{table}")')]
        use = [c for c in have if any(c.lower().startswith(x) for x in wanted)]
        return [v for c in use for (v,) in off.execute(f'SELECT "{c}" FROM "{table}"')]

    fda = _name_prefixes(col_values("us_fda_ndc_products", ["generic_name", "active_ingredients"])
                         + col_values("us_fda_drugsfda_products", ["active_ingredients"])
                         + col_values("ref_rxnorm_prescribable_concepts", ["str"]))
    ema = _name_prefixes(col_values("eu_ema_medicines", ["international non-proprietary", "inn", "active substance"])
                         + col_values("eu_ema_article57_products", ["active substance", "active_substance"]))
    off.close()
    rows, c = [], Counter()
    for norm, usan in con_main.execute("SELECT bahan_aktif_norm, nama_internasional_usan FROM ref_ingredient_crosswalk"):
        norm, usan = (norm or "").lower(), (usan or "").lower()
        in_fda_inn, in_fda_usan = norm in fda, bool(usan) and usan in fda
        in_ema = norm in ema or (bool(usan) and usan in ema)
        if in_fda_inn or in_fda_usan:
            res = "FDA" + (" + EMA" if in_ema else "")
        else:
            res = "EMA only" if in_ema else "no FDA/EMA counterpart"
        c[res] += 1
        rows.append({"ingredient": norm, "usan": usan, "fda_by_inn": in_fda_inn, "fda_by_usan": in_fda_usan,
                     "ema": in_ema, "result": res,
                     "inn_usan_note": "FDA uses the USAN name" if usan and usan != norm and in_fda_usan and not in_fda_inn else ""})
    return rows, c, tables


def write_csv(name: str, rows: list[dict]) -> str:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p = OUT_DIR / f"{name}.csv"
    if rows:
        pd.DataFrame(rows).to_csv(p, index=False)
    return p.relative_to(ROOT).as_posix()


def counter_table(c: Counter) -> str:
    return "\n".join(f"| {k} | {v} |" for k, v in sorted(c.items()))


def main() -> int:
    data = MedicineData.open_default()
    con = data.db
    names = kb_names(con)
    md = ["# Data checks for the pharmacist review", "",
          f"Generated by `python training/data_checks.py` on {date.today().isoformat()}. Offline only: nothing from SIDER, "
          "WHO ATC, Alodokter, FDA or EMA is shown in the app. The explanation texts are drafts awaiting pharmacist "
          "review and were not edited. Every \"review hint\" below is a question for the pharmacist, not a verdict.",
          "",
          "Indonesian card wording is compared with English reference terms through small keyword tables in "
          "`training/data_checks.py`. Anything a table cannot map is counted as **not checked**, never as a match.", ""]
    summary: list[tuple[str, str, int]] = []
    header_len = len(md)

    integ = check_integrity(data)
    md += ["## 1. Build integrity (register, stored cards, YOLO hints)", "", "| Check | Problems |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in integ.items()] + [""]
    summary += [("BPOM register / cards / YOLO map", k, v) for k, v in integ.items()]

    um = unmapped(con)
    md += ["## 2. Ingredients with no mapping (crosswalk)", "",
           "An ingredient here has no code on any of its rows. Unmapped DDInter means the app shows \"no data\" for it.", "",
           "| Mapping | Ingredients without it |", "|---|---|"] + [f"| {k} | {len(v)} |" for k, v in um.items()] + [""]
    for k, v in um.items():
        md += [f"<details><summary>No {k} mapping ({len(v)})</summary>", "", ", ".join(v), "", "</details>", ""]
    summary += [("ref_ingredient_crosswalk", f"ingredients without {k}", len(v)) for k, v in um.items()]

    se_rows, se_c = check_side_effects(names)
    md += ["## 3. Common reactions vs SIDER side effects", "", f"Detail: `{write_csv('sider_side_effects', se_rows)}`", "",
           "| Result (per card reaction) | Count |", "|---|---|", counter_table(se_c), ""]
    hints = [r for r in se_rows if r["result"].startswith("NOT")]
    md += [f"- {r['ingredient']}: \"{r['card_reaction']}\" not found among SIDER terms for {r['sider_drug']}" for r in hints] + [""]
    summary.append(("safety_side_effects_sider", "card reactions not found in SIDER", len(hints)))

    ind_rows, ind_c = check_indications(names)
    md += ["## 4. \"What it is for\" vs SIDER indications", "", f"Detail: `{write_csv('sider_indications', ind_rows)}`", "",
           "| Result (per ingredient) | Count |", "|---|---|", counter_table(ind_c), ""]
    hints = [r for r in ind_rows if r["result"].startswith("NOT")]
    md += [f"- {r['ingredient']} ({r['sider_drug']}): not in SIDER: {r['not_in_sider']}" for r in hints] + [""]
    summary.append(("ref_indications_sider", "ingredients with a use not in SIDER", len(hints)))

    atc_rows, atc_c = check_atc(names)
    md += ["## 5. Class label vs WHO ATC group", "", f"Detail: `{write_csv('atc_groups', atc_rows)}`", "",
           "| Result (per ingredient) | Count |", "|---|---|", counter_table(atc_c), ""]
    hints = [r for r in atc_rows if r["result"].startswith("DOES")]
    md += [f"- {r['ingredient']}: label \"{r['class_label']}\" expects {r['expected_atc']}, ATC codes {r['atc_codes']}" for r in hints] + [""]
    summary.append(("ref_atc_ddd_2026", "class labels that do not fit the ATC group", len(hints)))

    alo_rows, alo_c = check_alodokter(data)
    md += ["## 6. Alodokter indication text vs our cards", "",
           "The Alodokter file has doses and misaligned columns. Its dosage column is dropped and dose text is removed "
           "before comparing; no Alodokter text is copied here, only keyword sets.", "",
           f"Detail: `{write_csv('alodokter_indications', alo_rows)}`", "",
           "| Result (per Alodokter product) | Count |", "|---|---|", counter_table(alo_c), ""]
    hints = [r for r in alo_rows if r["result"].startswith("DISAGREES")]
    md += [f"- {r['bpom_name']} ({r['nie']}): Alodokter {{{r['alodokter_keywords']}}} vs card {{{r['card_keywords']}}}"
           for r in hints] + [""]
    summary.append(("id_alodokter_drug_info_flagged", "products whose indication disagrees with our card", len(hints)))

    off_rows, off_c, tables = check_official(con)
    md += ["## 7. Ingredients vs FDA / EMA / RxNorm (official registries)", ""]
    if tables:
        md += [f"Tables in `data/oma/official_registries.sqlite`: {', '.join(tables)}.", "",
               f"Detail: `{write_csv('official_registries', off_rows)}`", "",
               "| Result (per ingredient) | Count |", "|---|---|", counter_table(off_c), ""]
        none = [r["ingredient"] for r in off_rows if r["result"] == "no FDA/EMA counterpart"]
        usan = [f"{r['ingredient']} -> {r['usan']}" for r in off_rows if r["inn_usan_note"]]
        md += [f"<details><summary>No FDA/EMA counterpart ({len(none)})</summary>", "", ", ".join(none), "", "</details>", "",
               f"<details><summary>Found in FDA only under the USAN name ({len(usan)})</summary>", "", ", ".join(usan), "",
               "</details>", ""]
        summary.append(("FDA / EMA / RxNorm", "ingredients with no FDA/EMA counterpart", len(none)))
    else:
        md += ["Not run: `data/oma/official/csv/` is empty. Run `scripts/fetch_official_registries.py` first.", ""]

    md[header_len:header_len] =["## Summary: findings by dataset", "", "| Dataset | Finding | Count |", "|---|---|---|"] + \
              [f"| {d} | {f} | {n} |" for d, f, n in summary] + [""]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"Wrote {OUT_MD.relative_to(ROOT)}")
    for d, f, n in summary:
        print(f"  {d}: {f}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
