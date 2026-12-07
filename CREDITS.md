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
| Side effects and indications (`safety_side_effects_sider`, `ref_indications_sider`) | Not shown in the app. Offline checks only (`training/data_checks.py`) | SIDER 4.1 (2015) | **CC BY-NC-SA 4.0** |
| WHO ATC groups (`ref_atc_ddd_2026`) in the offline checks | Class-label check in `training/data_checks.md` | as above | Free for non-commercial use |
| Alodokter-derived text (`id_alodokter_drug_info_flagged`) | Not shown in the app and never used to build cards. Offline check only, doses removed first | Mendeley dataset z45bptxptf v2, scraped from Alodokter | See the dataset page |

## Official registries (offline checks only; `data/oma/official/`, `data/oma/official_registries.sqlite`)

Fetched by `scripts/fetch_official_registries.py`. Nothing from them is shown in the app.

| Data | Source | Licence / terms |
|---|---|---|
| NDC Directory, Drugs@FDA, enforcement reports, NSDE | openFDA (U.S. Food and Drug Administration) | Public domain (U.S. government work); openFDA terms of service |
| Orange Book data files | U.S. FDA | Public domain |
| Medicine data tables, Article 57 database | European Medicines Agency | EMA re-use terms: reproduction allowed with the source acknowledged |
| RxNorm Current Prescribable Content | U.S. National Library of Medicine | Free without a UMLS licence (prescribable subset only); NLM terms of use |

## Photo datasets

| Dataset | Status | Licence |
|---|---|---|
| MEDISEG (City, University of London, Figshare 28574786): pill images with segmentation masks | Downloaded to `data/datasets/mediseg/`; not used for training (pills, not packages) | CC BY 4.0 |
| MedPackID | Not found: no public source located. Not downloaded | Unknown |

## Package recognition

| Component | Source | Licence |
|---|---|---|
| Training photos | "Medicine Detection" v10 by innovisionaries-team, Roboflow Universe | CC BY 4.0 (credited on the About page) |
| Detector runtime and training | Ultralytics YOLO26 | AGPL-3.0: serving OMA to others over a network may require publishing its source or an Ultralytics licence. Fine for coursework; a public release needs a licence review |
| OCR | EasyOCR (JaidedAI) | Apache-2.0 |
