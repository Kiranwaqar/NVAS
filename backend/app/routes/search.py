from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.schemas.asset import AssetResponse
from app.schemas.vulnerability import VulnerabilityResponse
from app.services.auth import get_current_user

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get("/search")
def search(q: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    """
    Searches assets (IP, hostname, vendor, OS) and vulnerabilities
    (CVE ID, product) for a keyword.
    """

    keyword = f"%{q}%"

    assets = (
        db.query(Asset)
        .filter(
            Asset.ip_address.ilike(keyword)
            | Asset.hostname.ilike(keyword)
            | Asset.vendor.ilike(keyword)
            | Asset.os.ilike(keyword)
        )
        .all()
    )

    vulnerabilities = (
        db.query(Vulnerability)
        .filter(
            Vulnerability.cve_id.ilike(keyword)
            | Vulnerability.product.ilike(keyword)
        )
        .all()
    )

    return {
        "assets": [AssetResponse.model_validate(a) for a in assets],
        "vulnerabilities": [VulnerabilityResponse.model_validate(v) for v in vulnerabilities],
    }
