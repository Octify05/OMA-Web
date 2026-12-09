# OMA: AI training results

Three models were trained for OMA, an Indonesian medicine-label reader. Each was scored once on a held-out test split, against the method the app already uses.

| Model | Task | Data (train / val / test) | Baseline (test) | Trained model (test) | Target | Used in app? |
|---|---|---|---|---|---|---|
| A. Package detector (YOLO26n, fine-tuned) | Name 1 of 14 medicine packages in a photo | 612 / 74 / 43 images | mAP50 **0.989**, mAP50-95 **0.797** | mAP50 0.960, mAP50-95 0.766 | Report honestly vs baseline | No: baseline kept (not better on test) |
| B. Ingredient-name classifier (char n-gram TF-IDF + linear SVM) | Raw ingredient text → 1 of 1,405 ingredients | 1,174 / 252 / 252 strings | Noisy OCR-like text: **8.1%** top-1 | Noisy text: **92.8%** top-1, 99.2% top-3 (without "not sure") | ≥ baseline with "not sure" on | No: target missed (the "not sure" rule abstained on everything) |
| C. NIE corrector (learned OCR-error costs) | Fix a misread registration number, or say "not read clearly" | 10,404 / 2,230 / 2,230 NIEs | Exact lookup: 1.2% fixed | **56.7%** fixed, 0.36% wrong accepts | ≤ 0.5% wrong accepts | No: 0.70% wrong accepts when the NIE is not registered |

**Key points**
- **Leakage check:** image hashing found one test photo hidden in the training set under another file name. It was removed before training.
- **Test split:** each model was scored on it once, after all choices were made on validation.
- **Model C works overall:** it meets its target, but it is not used, because the risky case (an unregistered NIE) matters most.
- **Facts stay out of the models:** none of them produces drug facts, doses or safety verdicts. They only suggest candidates for the user to check.
