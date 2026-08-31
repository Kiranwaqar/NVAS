from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.auth import get_current_user
from app.services.ai_risk_service import (
    get_ai_risk_summary,
    get_model_info,
    get_top_ai_risk_assets,
    get_top_ai_risk_vulnerabilities,
)

router = APIRouter(
    prefix="/ai/risk",
    tags=["AI Risk"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/summary",
    summary="AI Risk Summary",
    description="Returns the network-wide composite AI risk score, derived from every stored vulnerability.",
)
def ai_risk_summary(db: Session = Depends(get_db)):
    return get_ai_risk_summary(db)


@router.get(
    "/vulnerabilities",
    summary="Top AI-Risk Vulnerabilities",
    description="Returns vulnerabilities ranked by the AI model's predicted risk score.",
)
def ai_risk_vulnerabilities(limit: int = 10, db: Session = Depends(get_db)):
    return get_top_ai_risk_vulnerabilities(db, limit)


@router.get(
    "/assets",
    summary="Top AI-Risk Assets",
    description="Returns assets ranked by their highest AI-predicted vulnerability risk score.",
)
def ai_risk_assets(limit: int = 10, db: Session = Depends(get_db)):
    return get_top_ai_risk_assets(db, limit)


@router.get(
    "/model-info",
    summary="AI Model Info",
    description="Returns the trained model's algorithm, evaluation metrics, and feature importances.",
)
def ai_model_info():
    return get_model_info()
