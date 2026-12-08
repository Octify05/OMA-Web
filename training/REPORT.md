# OMA: training report

OMA (Obat Aman) is a web app that reads the label of an Indonesian medicine package from a photo. It reads the name, strength, expiry date, batch and BPOM registration number (NIE). It then shows possible matching records from a copy of the BPOM register. This report covers the three AI models trained for it on 8 December 2026. All numbers come from the files in `training/reports/`. The settings and pass targets are in `training/config.json`.

## 1. The problem and where each model fits

| Model | Task | Where it would sit in OMA | Baseline it must beat |
|---|---|---|---|
| A. Package detector | Find and name one of 14 Indonesian medicine packages in a photo | Scan: "Package recognition" and the package-based candidates | The detector the app already uses (YOLO26n, trained earlier) |
| B. Ingredient-name classifier | Map raw ingredient text (e.g. "CHLORPHENIRAMINE MALEATE") to one of 1,405 canonical ingredients | Behind the label reader, to link ingredients read by OCR to reference data | `norm_ingredient()`, the rule-based normalizer that built the dataset |
| C. NIE corrector | Repair an OCR-read registration number (e.g. "DTL11I1641504A1") against the register, or answer "not read clearly" | Scan: the registration number used to find the product | Exact lookup (what the app does today) |

None of the models produces drug facts, doses or interaction verdicts. Facts come from the explanation cards, and those are drafts awaiting pharmacist review. No model uses `kb_penjelasan.py` as ground truth, and the Alodokter file is not used.

## 2. Data

| Model | Source | Size | Train / validation / test |
|---|---|---|---|
| A | "Medicine Detection" v10, Roboflow Universe (innovisionaries-team), CC BY 4.0 | 753 images, 14 classes | 612 / 74 / 43 images (Roboflow's own split, after removing leaked train copies) |
| B | `id_bpom_obat_bahan_aktif.csv` (BPOM register copy, snapshot 2026-09-07) and `ref_ingredient_crosswalk.csv` | 17,446 rows; 1,678 distinct raw strings; 1,405 classes | 1,174 / 252 / 252 distinct raw strings |
| C | NIEs in `id_bpom_obat_terdaftar.csv` | 14,869 NIEs, 14,864 in the standard format | 10,404 / 2,230 / 2,230 NIEs |

**Leakage checks.**
- **Model A:** every image was hashed: SHA-256 for exact copies, and a 64-bit difference hash for near copies at Hamming distance ≤ 4.
  - The hashes found one photo, `IMG_2607`, stored in train as `IMG_2607_png` and in test as `IMG_2607_jpg`. The earlier name check had missed it because of the different extension tag.
  - All three augmented train copies were removed, so train went from 615 to 612 images.
  - After that, no photo appears in two splits: by name 0, by exact hash 0, by near hash 0.
  - Note: the baseline detector was trained before this fix, so it saw that test photo during training. Its test score is slightly flattered.
- **Model B:** the split is by distinct raw string, ignoring case and spacing, so no identical string is in two splits.
  - Every class's canonical name and its crosswalk synonyms (USAN and RxNorm names) are always in training. The test therefore measures "a different spelling of an ingredient the model knows by name".
  - Test strings identical to a training name were removed from the clean test set: 121 of 252.
- **Model C:** the split is by NIE. Each NIE is in exactly one split.

## 3. Method and settings

**Model A.**
- Fine-tuned from the app's current weights, `models/baseline/medicine_detector_v1.pt`, with Ultralytics 8.4.230.
- Settings: 640 px images, batch 16, AdamW with a learning rate of 0.0005 on a cosine schedule, at most 60 epochs, early stop after 15 epochs without improvement, seed 0.
- It stopped at epoch 29; the best epoch on validation was 14. Training took 6 minutes on an RTX 4060 Laptop GPU (8 GB).
- Replace rule, fixed in the config before any test run: on the test split, mAP50-95 must rise by at least 0.02, mAP50 must not fall, and no class may drop by more than 0.05 mAP50-95.

**Model B.**
- Features: TF-IDF on character n-grams (2–5 characters, within words).
- Classifiers tried: logistic regression (C = 1, 10, 50) and a linear SVM (C = 0.1, 0.5, 2), the SVM with and without noise-augmented training copies. The best was chosen on validation.
- Logistic regression with augmentation was dropped from the grid after one validation fit took 190 s. This was decided before any test run.
- Noisy test input simulates OCR errors, with every noise setting fixed in the config before training:
  - letter/digit swaps such as O↔0, I↔1, S↔5, B↔8
  - dropped or doubled characters
  - a space added or removed
  - a strength stuck on the end, e.g. " 500 MG"
- Each string gets 5 variants generated with seed 7. The exact same noisy strings go to the baseline and to the model.
- When the baseline's output is not one of the 1,405 known ingredients, it counts as "not sure".
- Abstention rule, fixed beforehand: on validation, choose the threshold with the highest accuracy whose wrong-answer rate is not above the baseline's.

**Model C.**
- Simulated OCR errors with seed 11, 3 variants per NIE: letter/digit swaps (O/0, D/0, I/1, L/1, S/5, B/8, Z/2, G/6, A/4, T/7), and dropped or doubled characters.
- Substitution, drop and double costs were learned from the training split's error pairs. A frequent error costs about 0.1; an unseen one costs 1.0.
- Candidates: the 15 nearest register NIEs by plain edit distance, then re-scored with the learned costs.
- A candidate is accepted only if its cost is at most the threshold and it beats the second-best candidate by at least the margin. Otherwise the answer is "not read clearly".
- Threshold and margin were chosen on validation as the highest exact-match rate with a combined wrong-accept rate of at most 0.5%. The choice was threshold 0.3, margin 0.3.

## 4. Results (test split, scored once)

### Model A: package detector

| Model | mAP50 | mAP50-95 | Precision | Recall |
|---|---|---|---|---|
| **Baseline (current app model)** | **0.9885** | **0.7967** | **0.9616** | 0.9220 |
| Fine-tuned | 0.9602 | 0.7655 | 0.9400 | **0.9419** |

On validation the fine-tuned model looked slightly better: mAP50-95 0.8013 against 0.7955. On the held-out test split it was worse.
- **Replace rule:** failed on all three conditions.
  - mAP50-95 changed by −0.031.
  - mAP50 fell.
  - Three classes dropped by more than 0.05: bodrex −0.076, decolgen −0.095, intunal F −0.184.
- **Result:** the app keeps the baseline.

Per class, test split:

| Class | Baseline P | Baseline R | Baseline mAP50 | Baseline mAP50-95 | Fine-tuned P | Fine-tuned R | Fine-tuned mAP50 | Fine-tuned mAP50-95 |
|---|---|---|---|---|---|---|---|---|
| bodrex_bungkus | 0.954 | 1.000 | 1.000 | 0.751 | 0.953 | 1.000 | 1.000 | 0.676 |
| bodrexin_bungkus | 0.983 | 1.000 | 1.000 | 0.806 | 1.000 | 0.988 | 1.000 | 0.785 |
| decolgen_bungkus | 0.961 | 1.000 | 1.000 | 0.744 | 0.976 | 1.000 | 1.000 | 0.649 |
| intunalf_bungkus | 0.976 | 0.800 | 0.967 | 0.881 | 0.841 | 0.800 | 0.802 | 0.697 |
| inza_bungkus | 0.941 | 1.000 | 1.000 | 0.766 | 0.969 | 1.000 | 1.000 | 0.778 |
| neo rheumacyl_ecer | 1.000 | 0.779 | 1.000 | 0.813 | 0.990 | 0.750 | 0.917 | 0.789 |
| oskadon_biasa_bungkus | 0.979 | 1.000 | 1.000 | 0.768 | 0.984 | 1.000 | 1.000 | 0.776 |
| oskadon_sp_bungkus | 0.961 | 1.000 | 1.000 | 0.926 | 0.965 | 1.000 | 1.000 | 0.901 |
| panadol extra_bungkus | 0.957 | 1.000 | 1.000 | 0.889 | 0.952 | 1.000 | 1.000 | 0.917 |
| panadol paracetamol_bungkus | 0.898 | 0.800 | 0.967 | 0.731 | 0.822 | 1.000 | 0.833 | 0.720 |
| panadol_cold-Flu_bungkus | 1.000 | 0.862 | 1.000 | 0.726 | 0.988 | 1.000 | 1.000 | 0.703 |
| paramex_bungkus_luar | 0.955 | 1.000 | 1.000 | 0.955 | 0.960 | 1.000 | 1.000 | 1.000 |
| procold_bungkus | 0.968 | 1.000 | 1.000 | 0.767 | 0.965 | 1.000 | 1.000 | 0.722 |
| ultraflu_bungkus | 0.931 | 0.667 | 0.905 | 0.630 | 0.794 | 0.648 | 0.889 | 0.603 |

Figures:
- Training curves: `reports/model_a/training_curves.png`.
- Confusion matrices: `reports/model_a/confusion_matrix_baseline_test.png` and `confusion_matrix_candidate_test.png`.

**Example mistakes.** These are for the kept baseline at the app's 0.5 confidence threshold, matched to the true box at IoU ≥ 0.5. Only 5 of the 43 test images contain a mistake, so there are 5 pictures, not 10, in `reports/model_a/mistakes/`. Green boxes are the truth, red boxes the prediction.

| # | Image | Mistake |
|---|---|---|
| 1 | IMG-20231110-WA0043 | Extra "panadol paracetamol" box (0.81). The picture shows a real Panadol pack that the dataset did not label, so this is a labelling gap, not a model error |
| 2 | IMG_20231020_104105 | Extra "ultraflu" box (0.55) |
| 3 | IMG_20231026_160000 | Missed an Intunal F pack |
| 4 | photo_2023-10-20_10-34-26 | Missed an Ultraflu pack |
| 5 | photo_2023-10-20_10-36-38 | Missed a Panadol Cold & Flu pack |

### Model B: ingredient-name classifier

Chosen on validation: linear SVM, C = 2, with noise augmentation (validation top-1 91.9%).

| Test set | Method | Top-1 accuracy | Top-3 accuracy | Wrong | "Not sure" |
|---|---|---|---|---|---|
| Noisy OCR-like text (1,231 strings) | Baseline (rule-based) | 8.1% | (one answer only) | 0.08% | 91.8% |
| | Model, no abstention | **92.8%** | 99.2% | 7.2% | 0% |
| | Model, pre-set abstention rule | 0.0% | | 0.0% | 100% |
| Clean held-out spellings (131 strings) | Baseline (rule-based) | **100%** (by construction) | | 0% | 0% |
| | Model, no abstention | 95.4% | 100% | 4.6% | 0% |

Classes the model knew only by name, never by a raw string in training (noisy set, 1,000 strings): the baseline got 7.5% right. The model with the pre-set abstention rule said "not sure" to all of them.

**Target missed.** The target was top-1 accuracy at least equal to the baseline's on the noisy test set, with abstention on. The model scored 0.0% against the baseline's 8.1%.
- **Cause:** a flaw in my confidence score, not in the classifier. I turned the SVM's margins into confidences with a softmax over 1,405 classes. That makes every confidence tiny (the highest on validation was 0.008), so every threshold from 0.2 to 0.9 abstained on everything.
- **Not re-run:** the test split was not scored again after this was found.
- **Validation-only follow-up:** a confidence based on the gap between the top two SVM scores, in `reports/model_b/validation_abstention_margin.json`.
  - It shows the real trade-off. At a gap of 0.3, validation accuracy is 86.0%, wrong 2.9% and "not sure" 11.1%. At 0.8, it is 65.8%, 1.1% and 33.1%. The baseline is 8.6% right with 0.08% wrong.
  - No threshold brings the model's wrong-answer rate down to the baseline's, because the baseline almost never gives a wrong answer: it simply fails to answer 91% of the time.

**Rarest classes.** The 15 rarest classes in the noisy test set (one data row each, 5 noisy strings each):
- The baseline got 5 of 75 right.
- The model with the pre-set abstention rule answered "not sure" to all 75 and made no wrong guesses.
- Details: `reports/model_b/metrics.json` → `rarest_classes_test_noisy`.

**Used in the app:** no. It missed the target, and nothing in the app consumes it yet.

### Model C: NIE corrector

Test split, scored once. For each condition the columns are correct / wrong accept / "not read clearly".

| Method | NIE in the register (6,690 reads) | NIE NOT in the register (6,690 reads) | Wrong accepts, both |
|---|---|---|---|
| Baseline: exact lookup | 1.2% / 0.01% / 98.7% | 0% / **0.00%** / 100% | 0.01% |
| Corrector (threshold 0.3, margin 0.3) | **56.7%** / 0.01% / 43.3% | 0% / 0.70% / 99.3% | **0.36%** |

**Target met** on the test set as a whole: 0.36% wrong accepts against the 0.5% limit.

**Not used in the app.** When the NIE is not in the register, the corrector wrongly accepts 0.70% of reads, where exact lookup accepts none. That is the risky case: it could make an unregistered pack look registered.

Most frequent learned substitutions (OCR read → true character): I→1 (5,982), O→0 (4,207), Z→2 (2,848), 1→L (1,869), 4→A (1,850), 0→D (1,692).

## 5. Limits and risks

- **Model A**
  - It recognises only 14 packages. Any other medicine is either not recognised or given a look-alike name, so the app marks every detection "Unverified".
  - The test set has 43 images, so differences of a few points are within noise.
  - The dataset has at least one unlabelled package (mistake #1).
- **Model B**
  - The baseline produced the labels, so clean-text accuracy cannot beat 100%.
  - The noise is simulated, not taken from real OCR output.
  - About 1,240 of the 1,405 classes have a single raw spelling, so most classes are learned from their names alone.
  - With a working "not sure" rule, it still answers wrongly more often than the baseline.
- **Model C**
  - The noise is simulated. There is no labelled set of real NIE photos, and the project has too few photos with a readable NIE to learn from.
  - The risk lies in the not-in-register case, which is exactly the counterfeit or unregistered product.
- **All models**
  - They give candidates, never verdicts. No model checks registration status, safety or authenticity.
  - Licences: the Roboflow photos are CC BY 4.0. Ultralytics YOLO is AGPL-3.0. DDInter and SIDER (used only in offline checks) are CC BY-NC-SA 4.0. This is fine for coursework, but a public release needs a licence review (see `CREDITS.md`).

## 6. How to rerun everything

Run from the project folder on Windows. The first two commands use the training environment (`.venv-train`), the third uses the app environment (`.venv`).

```
.venv-train\Scripts\python training\prepare_dataset.py
.venv-train\Scripts\python training\finetune_detector.py
.venv\Scripts\python training\nie_corrector.py
.venv-train\Scripts\python training\ingredient_classifier.py
.venv-train\Scripts\python training\model_b_validation_abstention.py
```

- `prepare_dataset.py` copies the Roboflow export from `Downloads\Medicine_Detection.v10i.yolo26` and removes leaked train copies.
- `finetune_detector.py` trains Model A (about 6 minutes on the GPU). Add `--eval-only` to only evaluate existing weights.
- `nie_corrector.py` runs Model C (about 2 minutes on the CPU).
- `ingredient_classifier.py` runs Model B (about 25 minutes on the CPU).
- `model_b_validation_abstention.py` is the validation-only follow-up (about 2 minutes).

**Requirements:**
- Models B and C read `data/oma/*.csv`. Copy these from the OMA-datasets package.
- The training environment needs `requirements-train.txt` plus `scikit-learn` and `pandas`.

**Settings and targets:** `training/config.json` (seed 42 for splits). Results go to `training/reports/model_a|model_b|model_c/`.
