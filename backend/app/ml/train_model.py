"""
Trains the AI vulnerability risk model.

Target label: the risk score used to train against is formula-derived, not
independently verified ground truth -- there is no public dataset of "the
correct risk score, 0-100" for a CVE (that number is inherently
context-dependent: which asset, how exposed, etc.). The formula blends CVSS
+ EPSS + EPSS percentile with a small severity-consistency nudge, using the
same signals (and similar weighting) as the existing rule-based
`risk_service.py`, just at single-vulnerability granularity, plus injected
noise so the model has to learn genuine nonlinear interactions rather than
memorize a linear formula. The *features* it trains on (cvss_score,
epss_score, epss_percentile, severity) are all real, from
collect_training_data.py.

Validation against real ground truth: CISA's Known Exploited Vulnerabilities
(KEV) catalog lists CVEs with *confirmed* real-world exploitation -- actual
ground truth, not an estimate. is_kev is deliberately left OUT of both the
training features and the label formula, specifically so the check below
isn't circular: after training on CVSS/EPSS/severity alone, with the model
never told which CVEs are KEV-listed, we check whether it still scores
real confirmed-exploited CVEs higher than non-exploited ones anyway. If it
does, that's genuine external validation, not a result baked in by
construction.

Run with:
    python -m app.ml.train_model
"""

import csv
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import (
    accuracy_score,
    mean_absolute_error,
    precision_recall_fscore_support,
    r2_score,
)
from sklearn.model_selection import train_test_split

from app.services.risk_service import determine_risk_level

DATA_PATH = Path(__file__).resolve().parent / "data" / "training_data.csv"
MODEL_PATH = Path(__file__).resolve().parent / "risk_model.pkl"
METRICS_PATH = Path(__file__).resolve().parent / "model_metrics.json"

SEVERITY_ORDINAL = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
SEVERITY_BONUS = {"LOW": -3.0, "MEDIUM": 0.0, "HIGH": 2.0, "CRITICAL": 5.0}

RANDOM_STATE = 42


def load_rows():
    with open(DATA_PATH, newline="") as f:
        return list(csv.DictReader(f))


def build_features_and_labels(rows, rng):
    features = []
    labels = []
    kev_flags = []

    for row in rows:
        severity = row["severity"].upper()
        if severity not in SEVERITY_ORDINAL:
            continue

        cvss = float(row["cvss_score"])
        epss = float(row["epss_score"])
        percentile = float(row["epss_percentile"])
        severity_ordinal = SEVERITY_ORDINAL[severity]

        cvss_scaled = (cvss / 10.0) * 100
        epss_scaled = epss * 100
        percentile_scaled = percentile * 100

        base = 0.6 * cvss_scaled + 0.3 * epss_scaled + 0.1 * percentile_scaled
        noise = rng.normal(0, 4)
        target = float(np.clip(base + SEVERITY_BONUS[severity] + noise, 0, 100))

        features.append([cvss, epss, percentile, severity_ordinal])
        labels.append(target)
        kev_flags.append(int(row.get("is_kev", 0) or 0))

    return np.array(features), np.array(labels), np.array(kev_flags)


def main():
    rows = load_rows()
    print(f"Loaded {len(rows)} real CVE records from {DATA_PATH}")

    rng = np.random.default_rng(RANDOM_STATE)
    X, y, kev = build_features_and_labels(rows, rng)
    print(f"Built {len(X)} labeled training examples ({kev.sum()} are CISA KEV-confirmed).")

    X_train, X_test, y_train, y_test, kev_train, kev_test = train_test_split(
        X, y, kev, test_size=0.2, random_state=RANDOM_STATE
    )

    model = RandomForestRegressor(
        n_estimators=200,
        max_depth=12,
        random_state=RANDOM_STATE,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)

    y_pred = model.predict(X_test)

    mae = mean_absolute_error(y_test, y_pred)
    r2 = r2_score(y_test, y_pred)

    true_levels = [determine_risk_level(score) for score in y_test]
    pred_levels = [determine_risk_level(score) for score in y_pred]

    accuracy = accuracy_score(true_levels, pred_levels)
    precision, recall, f1, _ = precision_recall_fscore_support(
        true_levels, pred_levels, average="weighted", zero_division=0
    )

    feature_names = ["cvss_score", "epss_score", "epss_percentile", "severity_ordinal"]
    feature_importances = dict(zip(feature_names, model.feature_importances_.tolist()))

    # ---------------------------------------------------------------
    # Ground-truth validation against CISA KEV -- is_kev was never part
    # of training (not a feature, not in the label formula), so this is
    # an honest, non-circular check: does the model, using only
    # CVSS/EPSS/severity, still end up agreeing with real-world
    # confirmed exploitation data it was never shown?
    # ---------------------------------------------------------------
    kev_mask = kev_test == 1
    non_kev_mask = kev_test == 0

    kev_validation = {
        "kev_cves_in_test_set": int(kev_mask.sum()),
        "avg_predicted_score_kev": round(float(y_pred[kev_mask].mean()), 2) if kev_mask.any() else None,
        "avg_predicted_score_non_kev": round(float(y_pred[non_kev_mask].mean()), 2) if non_kev_mask.any() else None,
    }
    if kev_validation["avg_predicted_score_kev"] is not None and kev_validation["avg_predicted_score_non_kev"] is not None:
        kev_validation["difference"] = round(
            kev_validation["avg_predicted_score_kev"] - kev_validation["avg_predicted_score_non_kev"], 2
        )

    metrics = {
        "algorithm": "RandomForestRegressor",
        "training_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "mae": round(float(mae), 3),
        "r2": round(float(r2), 4),
        "accuracy": round(float(accuracy), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1": round(float(f1), 4),
        "feature_importances": {k: round(v, 4) for k, v in feature_importances.items()},
        "kev_ground_truth_validation": kev_validation,
    }

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH)

    with open(METRICS_PATH, "w") as f:
        json.dump(metrics, f, indent=2)

    print("\n=== Model evaluation ===")
    for key, value in metrics.items():
        print(f"{key}: {value}")

    print(f"\nSaved model to {MODEL_PATH}")
    print(f"Saved metrics to {METRICS_PATH}")


if __name__ == "__main__":
    main()
