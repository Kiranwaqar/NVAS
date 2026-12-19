"""
Trains the exploitation-prediction model and evaluates it honestly.

The question the model answers: what is the probability that this CVE has
been exploited in the real world? It is a standard supervised binary
classifier:

- Label: 1 if the CVE is in CISA's Known Exploited Vulnerabilities (KEV)
  catalog, else 0. Real, published ground truth; nothing is calculated.
- Inputs: the CVE's eight official CVSS v3 base metrics and its CWE weakness
  type (app/ml/features.py, which also explains the scope: CVEs published
  from 2016 with a CVSS v3 vector).
- Algorithm: scikit-learn's HistGradientBoostingClassifier (gradient-boosted
  decision trees; Friedman, 2001; Pedregosa et al., 2011). It treats CWE as a
  category and handles a missing CWE natively.

Correcting for the sampling: the training data over-represents exploited
CVEs on purpose (all of KEV plus a time-stratified random sample of
everything else; see collect_training_data.py). A model trained on it would overstate every
probability. Predictions are corrected to the real share of exploited CVEs
with the standard prior-shift adjustment of Saerens, Latinne and
Decaestecker (2002), "Adjusting the outputs of a classifier to new a priori
probabilities: a simple procedure", Neural Computation 14(1):21-41:

    p' = (pi/pi_s) p / [ (pi/pi_s) p + ((1-pi)/(1-pi_s)) (1-p) ]

where pi_s is the share of exploited CVEs in the training data and pi the
share among all in-scope CVEs in NVD.

Evaluation, on a held-out 20% the model never sees during training:
- ROC AUC: the chance the model ranks a random exploited CVE above a random
  non-exploited one. It does not depend on the class mix, so it is valid
  under this sampling design.
- Average precision (area under the precision-recall curve).
- Brier score (accuracy of the probabilities).
- Benchmarks on the same CVEs: ranking by CVSS base score alone, and by
  FIRST's EPSS. EPSS itself uses publicly reported exploitation among its
  inputs (Jacobs et al., 2023), so it is a strong reference, not an
  independent one.
- Which inputs matter: permutation importance (Breiman, 2001) on the
  held-out set.
- A stricter, time-based check: a second model trained only on CVEs
  published before 2023 and tested on those published from 2023, i.e. on
  vulnerabilities newer than anything it learned from. (Recent CVEs have had
  less time to be confirmed as exploited, so their labels are less complete.)

Run with:
    python -m app.ml.train_model
"""

import csv
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import train_test_split

from app.ml.features import CWE_FEATURE_INDEX, CWE_PLACEHOLDERS, FEATURE_NAMES, build_features

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_PATH = DATA_DIR / "training_data.csv"
METADATA_PATH = DATA_DIR / "training_data_metadata.json"
MODEL_PATH = Path(__file__).resolve().parent / "exploit_model.pkl"
METRICS_PATH = Path(__file__).resolve().parent / "model_metrics.json"

RANDOM_STATE = 42
TEST_SIZE = 0.2
TEMPORAL_SPLIT = "2023-01-01"  # time-based check: train before, test from this date
TOP_CWES = 40  # the most common CWEs get their own category; the rest share "other"


def adjust_to_population(p, sample_prevalence, population_prevalence):
    """Saerens et al. (2002) prior-shift correction (see the module docstring)."""

    p = np.asarray(p, dtype=float)
    pos = (population_prevalence / sample_prevalence) * p
    neg = ((1 - population_prevalence) / (1 - sample_prevalence)) * (1 - p)
    return pos / (pos + neg)


def new_model():
    categorical = np.zeros(len(FEATURE_NAMES), dtype=bool)
    categorical[CWE_FEATURE_INDEX] = True
    return HistGradientBoostingClassifier(
        categorical_features=categorical,
        learning_rate=0.05,
        max_iter=500,
        early_stopping=True,
        validation_fraction=0.1,
        random_state=RANDOM_STATE,
    )


def _float_or_nan(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan


def main():
    with open(DATA_PATH, newline="") as f:
        rows = list(csv.DictReader(f))
    with open(METADATA_PATH) as f:
        metadata = json.load(f)

    y = np.array([int(r["is_kev"]) for r in rows])
    print(f"Loaded {len(rows)} CVEs ({y.sum()} exploited / in CISA KEV).")

    train_rows, test_rows, y_train, y_test = train_test_split(
        rows, y, test_size=TEST_SIZE, random_state=RANDOM_STATE, stratify=y
    )

    # CWE categories come from the training split only, so nothing about the
    # test CVEs influences how the model is built.
    cwe_counts = Counter(
        r["cwe"] for r in train_rows if r["cwe"] and r["cwe"] not in CWE_PLACEHOLDERS
    )
    cwe_codes = {cwe: i for i, (cwe, _) in enumerate(cwe_counts.most_common(TOP_CWES))}
    cwe_codes["__other__"] = len(cwe_codes)

    def matrix(subset):
        return np.array([
            build_features(r["cvss3_vector"], r["cwe"], cwe_codes)
            for r in subset
        ])

    X_train, X_test = matrix(train_rows), matrix(test_rows)

    model = new_model()
    model.fit(X_train, y_train)

    # ------------------------------------------------------------------
    # Evaluation on the held-out CVEs
    # ------------------------------------------------------------------
    p_test = model.predict_proba(X_test)[:, 1]

    cvss_test = np.array([_float_or_nan(r["cvss_score"]) for r in test_rows])
    epss_test = np.array([_float_or_nan(r["epss_score"]) for r in test_rows])
    has_epss = ~np.isnan(epss_test)

    def scores(y_true, ranking):
        return {
            "roc_auc": round(float(roc_auc_score(y_true, ranking)), 4),
            "average_precision": round(float(average_precision_score(y_true, ranking)), 4),
        }

    evaluation = {
        "model": {**scores(y_test, p_test),
                  "brier_score": round(float(brier_score_loss(y_test, p_test)), 4)},
        "benchmark_cvss_base_score": scores(y_test, np.nan_to_num(cvss_test)),
        # EPSS has no score for a few CVEs; compare all three on the same CVEs.
        "on_cves_with_epss": {
            "cves": int(has_epss.sum()),
            "model": scores(y_test[has_epss], p_test[has_epss]),
            "benchmark_epss": scores(y_test[has_epss], epss_test[has_epss]),
        },
    }

    # ------------------------------------------------------------------
    # Time-based check
    # ------------------------------------------------------------------
    older = [r for r in rows if r["published"][:10] < TEMPORAL_SPLIT]
    newer = [r for r in rows if r["published"][:10] >= TEMPORAL_SPLIT]
    y_older = np.array([int(r["is_kev"]) for r in older])
    y_newer = np.array([int(r["is_kev"]) for r in newer])
    temporal_model = new_model()
    temporal_model.fit(matrix(older), y_older)
    p_newer = temporal_model.predict_proba(matrix(newer))[:, 1]
    cvss_newer = np.array([_float_or_nan(r["cvss_score"]) for r in newer])
    evaluation["time_based_check"] = {
        "trained_on": f"CVEs published before {TEMPORAL_SPLIT} ({len(older)}, {int(y_older.sum())} exploited)",
        "tested_on": f"CVEs published from {TEMPORAL_SPLIT} ({len(newer)}, {int(y_newer.sum())} exploited)",
        "model": scores(y_newer, p_newer),
        "benchmark_cvss_base_score": scores(y_newer, np.nan_to_num(cvss_newer)),
    }

    importance = permutation_importance(
        model, X_test, y_test, scoring="roc_auc", n_repeats=10, random_state=RANDOM_STATE
    )
    feature_importance = {
        name: round(float(value), 4)
        for name, value in sorted(
            zip(FEATURE_NAMES, importance.importances_mean), key=lambda item: -item[1]
        )
    }

    # ------------------------------------------------------------------
    # Prevalences for the sampling correction
    # ------------------------------------------------------------------
    sample_prevalence = float(y_train.mean())
    cves_in_scope = metadata["nvd_cves_published_in_scope_period"] * metadata["share_in_scope"]
    population_prevalence = metadata["kev_cves_in_scope"] / cves_in_scope

    joblib.dump({
        "model": model,
        "cwe_codes": cwe_codes,
        "feature_names": FEATURE_NAMES,
        "sample_prevalence": sample_prevalence,
        "population_prevalence": population_prevalence,
    }, MODEL_PATH)

    metrics = {
        "task": "Probability that a CVE has been exploited in the wild (listed in CISA KEV)",
        "algorithm": "HistGradientBoostingClassifier (scikit-learn)",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_collected_at": metadata["collected_at"],
        "scope": metadata["scope"],
        "training_cves": len(train_rows),
        "test_cves": len(test_rows),
        "exploited_in_training": int(y_train.sum()),
        "exploited_in_test": int(y_test.sum()),
        "boosting_iterations": int(model.n_iter_),
        "features": FEATURE_NAMES,
        "sample_prevalence": round(sample_prevalence, 6),
        "population_prevalence": round(population_prevalence, 6),
        "evaluation": evaluation,
        "permutation_importance_roc_auc": feature_importance,
        "notes": [
            "Probabilities served by the API are corrected from the training mix to the "
            "real share of exploited CVEs (Saerens et al., 2002).",
            "Brier score and average precision are measured at the training mix of "
            "exploited CVEs; ROC AUC does not depend on the mix.",
            "EPSS uses publicly reported exploitation among its inputs, so it is a strong "
            "reference rather than an independent one.",
        ],
    }
    with open(METRICS_PATH, "w") as f:
        json.dump(metrics, f, indent=2)

    print(json.dumps(evaluation, indent=2))
    print(f"Population share of exploited CVEs: {population_prevalence:.4%} "
          f"(training mix: {sample_prevalence:.2%})")
    print(f"Saved model to {MODEL_PATH} and metrics to {METRICS_PATH}")


if __name__ == "__main__":
    main()
