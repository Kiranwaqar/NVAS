import json
from pathlib import Path

import joblib

from sqlalchemy.orm import Session

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.services.risk_service import determine_risk_level

MODEL_PATH = Path(__file__).resolve().parent.parent / "ml" / "risk_model.pkl"
METRICS_PATH = Path(__file__).resolve().parent.parent / "ml" / "model_metrics.json"

SEVERITY_ORDINAL = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

_model = None


def _get_model():
    """Lazily loads the trained model once per process."""
    global _model

    if _model is None:
        if not MODEL_PATH.exists():
            raise RuntimeError(
                "AI risk model not found. Run "
                "'python -m app.ml.collect_training_data' then "
                "'python -m app.ml.train_model' first."
            )
        model = joblib.load(MODEL_PATH)
        # The model is trained with n_jobs=-1, which makes every predict()
        # start a thread pool: ~0.25 s of overhead per call, even for one row.
        # Requests score small batches, where one thread is far faster.
        if hasattr(model, "n_jobs"):
            model.n_jobs = 1
        _model = model

    return _model


def _features(cvss, epss, epss_percentile, severity):
    severity_ordinal = SEVERITY_ORDINAL.get((severity or "").upper(), 0)
    return [cvss or 0.0, epss or 0.0, epss_percentile or 0.0, severity_ordinal]


def _clamp(score) -> float:
    return max(0.0, min(100.0, round(float(score), 2)))


def predict_ai_risk(cvss: float, epss: float, epss_percentile: float, severity: str) -> float:
    """Returns a 0-100 AI-predicted risk score for a single vulnerability."""

    score = _get_model().predict([_features(cvss, epss, epss_percentile, severity)])[0]
    return _clamp(score)


def _score_vulnerabilities(vulnerabilities) -> list[float]:
    """Scores many vulnerabilities with one model call (one call per row is slow)."""

    if not vulnerabilities:
        return []

    rows = [
        _features(v.cvss_score, v.epss_score, v.epss_percentile, v.severity or "LOW")
        for v in vulnerabilities
    ]
    return [_clamp(score) for score in _get_model().predict(rows)]


def get_ai_risk_summary(db: Session):
    """Network-wide composite AI risk score, derived from every stored vulnerability."""

    vulnerabilities = db.query(Vulnerability).all()

    if not vulnerabilities:
        return {
            "composite_risk": 0.0,
            "security_score": 100.0,
            "vulnerabilities_scored": 0,
            "assets_at_risk": 0,
        }

    scores = _score_vulnerabilities(vulnerabilities)
    composite = round(sum(scores) / len(scores), 2)
    assets_at_risk = len({v.asset_id for v in vulnerabilities if v.asset_id is not None})

    return {
        "composite_risk": composite,
        "security_score": round(100.0 - composite, 2),
        "vulnerabilities_scored": len(scores),
        "assets_at_risk": assets_at_risk,
    }


def get_top_ai_risk_vulnerabilities(db: Session, limit: int = 10):
    """Every vulnerability, scored by the model and ranked highest-risk first."""

    vulnerabilities = db.query(Vulnerability).all()

    scored = [
        {
            "id": v.id,
            "cve": v.cve_id,
            "severity": v.severity,
            "cvss": v.cvss_score,
            "epss": v.epss_score,
            "product": v.product,
            "version": v.version,
            "description": v.description,
            "asset_id": v.asset_id,
            "ai_risk_score": score,
        }
        for v, score in zip(vulnerabilities, _score_vulnerabilities(vulnerabilities))
    ]

    scored.sort(key=lambda item: item["ai_risk_score"], reverse=True)
    return scored[:limit]


def get_top_ai_risk_assets(db: Session, limit: int = 10):
    """Vulnerabilities grouped by asset, aggregated to a per-asset AI risk score."""

    vulnerabilities = [
        v for v in db.query(Vulnerability).all() if v.asset_id is not None
    ]

    by_asset = {}
    for v, score in zip(vulnerabilities, _score_vulnerabilities(vulnerabilities)):
        entry = by_asset.setdefault(v.asset_id, {"scores": [], "count": 0})
        entry["scores"].append(score)
        entry["count"] += 1

    if not by_asset:
        return []

    assets_by_id = {
        asset.id: asset
        for asset in db.query(Asset).filter(Asset.id.in_(by_asset.keys())).all()
    }

    results = []
    for asset_id, entry in by_asset.items():
        asset = assets_by_id.get(asset_id)
        ai_risk_score = round(max(entry["scores"]), 2)
        results.append({
            "asset_id": asset_id,
            "hostname": asset.hostname if asset else None,
            "ip_address": asset.ip_address if asset else None,
            "ai_risk_score": ai_risk_score,
            "ai_risk_level": determine_risk_level(ai_risk_score),
            "vulnerability_count": entry["count"],
        })

    results.sort(key=lambda item: item["ai_risk_score"], reverse=True)
    return results[:limit]


def get_model_info():
    """Returns the saved training/evaluation metrics for transparency."""

    if not METRICS_PATH.exists():
        raise RuntimeError(
            "Model metrics not found. Run 'python -m app.ml.train_model' first."
        )

    with open(METRICS_PATH) as f:
        return json.load(f)
