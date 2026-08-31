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
        _model = joblib.load(MODEL_PATH)

    return _model


def predict_ai_risk(cvss: float, epss: float, epss_percentile: float, severity: str) -> float:
    """Returns a 0-100 AI-predicted risk score for a single vulnerability."""

    model = _get_model()
    severity_ordinal = SEVERITY_ORDINAL.get((severity or "").upper(), 0)

    features = [[cvss or 0.0, epss or 0.0, epss_percentile or 0.0, severity_ordinal]]
    score = float(model.predict(features)[0])

    return max(0.0, min(100.0, round(score, 2)))


def _score_vulnerability(vuln: Vulnerability) -> float:
    return predict_ai_risk(
        vuln.cvss_score or 0.0,
        vuln.epss_score or 0.0,
        vuln.epss_percentile or 0.0,
        vuln.severity or "LOW",
    )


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

    scores = [_score_vulnerability(v) for v in vulnerabilities]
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
            "ai_risk_score": _score_vulnerability(v),
        }
        for v in vulnerabilities
    ]

    scored.sort(key=lambda item: item["ai_risk_score"], reverse=True)
    return scored[:limit]


def get_top_ai_risk_assets(db: Session, limit: int = 10):
    """Vulnerabilities grouped by asset, aggregated to a per-asset AI risk score."""

    vulnerabilities = db.query(Vulnerability).all()

    by_asset = {}
    for v in vulnerabilities:
        if v.asset_id is None:
            continue
        score = _score_vulnerability(v)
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
