# Credits and data licences

OMA uses the data below. **Before any public release**, the CC BY-NC-SA sources need visible attribution inside
the app (today they are credited only here, in the README, and in each record's Source line), and they rule out
commercial use. Replace them before OMA is monetised (FDA label `drug_interactions` sections are public domain).

## Medicine data (OMA-datasets package, built 8 Dec 2026; `data/oma/`)

| Data | Used for in OMA | Source | Licence / terms |
|---|---|---|---|
| BPOM registered medicines (`id_bpom_obat_terdaftar`, `id_bpom_obat_bahan_aktif`) | Database search and records, scan candidates, registration status | BPOM e-Registration Obat export, snapshot 2026-09-07, third-party copy via github.com/dhanarkusuma/ddi-qa-dataset | No licence file. Not a live official source: verify every NIE at cekbpom.pom.go.id |
| Drug–drug interactions (`safety_ddi_pairs_ddinter`) | "Interactions" section of a record | DDInter 2.0 public download | **CC BY-NC-SA 4.0** (attribution, non-commercial, share-alike) |
| Ingredient crosswalk (`ref_ingredient_crosswalk`) | Maps Indonesian/INN ingredient names to DDInter | Derived from RxNorm (U.S. National Library of Medicine) aliases plus a curated INN↔USAN list | RxNorm terms of use |
| WHO ATC codes (`atc_code`, `ref_atc_ddd_2026`) | Group sentence for ingredients without an explanation ("Termasuk obat untuk ...") | WHO Collaborating Centre ATC/DDD index 2026, via the fabkury/atcd scraper | Free for non-commercial use; commercial use needs the official file |
| Plain-language explanations (`services/oma_kb/kb_penjelasan.py`) | Uses, warnings, before taking, side effects | Written for OMA from standard label information | **Draft: must be reviewed by a pharmacist before launch** |
| Side effects and indications (`safety_side_effects_sider`, `ref_indications_sider`) | Not used by the app (in the database file only) | SIDER 4.1 (2015) | **CC BY-NC-SA 4.0** |
| Alodokter-derived text (`id_alodokter_drug_info_flagged`) | Not used by the app (structurally broken; contains doses) | Mendeley dataset z45bptxptf v2, scraped from Alodokter | See the dataset page |

## Package recognition

| Component | Source | Licence |
|---|---|---|
| Training photos | "Medicine Detection" v10 by innovisionaries-team, Roboflow Universe | CC BY 4.0 (credited on the About page) |
| Detector runtime and training | Ultralytics YOLO26 | AGPL-3.0: serving OMA to others over a network may require publishing its source or an Ultralytics licence |
| OCR | EasyOCR (JaidedAI) | Apache-2.0 |
