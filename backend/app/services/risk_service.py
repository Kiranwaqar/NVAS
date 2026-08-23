from sqlalchemy.orm import Session

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability


def determine_risk_level(score: float):
    """
    Converts the calculated risk score into a risk level.
    """

    if score >= 70:
        return "CRITICAL"

    elif score >= 40:
        return "HIGH"

    elif score >= 20:
        return "MEDIUM"

    return "LOW"


def calculate_asset_risk(asset_id: int, db: Session):
    """
    Calculates the overall risk score for an asset.

    Risk is based on:
    - Highest CVSS score
    - Average EPSS score
    - Vulnerability severity counts

    Final risk score is normalized to a 0-100 range.
    """

    asset = (
        db.query(Asset)
        .filter(Asset.id == asset_id)
        .first()
    )

    if not asset:
        return

    vulnerabilities = (
        db.query(Vulnerability)
        .filter(Vulnerability.asset_id == asset_id)
        .all()
    )

    # ---------------------------------
    # No vulnerabilities
    # ---------------------------------

    if not vulnerabilities:

        asset.risk_score = 0.0
        asset.risk_level = "LOW"

        db.commit()

        return

    # ---------------------------------
    # Highest CVSS
    # ---------------------------------

    highest_cvss = max(
        v.cvss_score or 0.0
        for v in vulnerabilities
    )

    # Keep CVSS within the valid 0-10 range
    highest_cvss = min(max(highest_cvss, 0.0), 10.0)

    # Convert CVSS (0-10) to a 0-60 contribution
    cvss_component = (highest_cvss / 10) * 60

    # ---------------------------------
    # Severity Counts
    # ---------------------------------

    critical = 0
    high = 0
    medium = 0
    low = 0

    epss_total = 0.0

    for vulnerability in vulnerabilities:

        severity = (
            vulnerability.severity or ""
        ).upper()

        if severity == "CRITICAL":
            critical += 1

        elif severity == "HIGH":
            high += 1

        elif severity == "MEDIUM":
            medium += 1

        elif severity == "LOW":
            low += 1

        epss_total += (
            vulnerability.epss_score or 0.0
        )

    # ---------------------------------
    # Average EPSS
    # ---------------------------------

    average_epss = epss_total / len(vulnerabilities)

    # Keep EPSS within the valid 0-1 range
    average_epss = min(max(average_epss, 0.0), 1.0)

    # Convert EPSS (0-1) to a 0-25 contribution
    epss_component = average_epss * 25

    # ---------------------------------
    # Vulnerability Count Component
    # ---------------------------------

    severity_component = (
        (critical * 8)
        + (high * 5)
        + (medium * 2)
        + (low * 0.5)
    )

    # ---------------------------------
    # Final Risk Score
    # ---------------------------------

    risk_score = (
        cvss_component
        + epss_component
        + severity_component
    )

    # Ensure score stays within 0-100
    risk_score = min(risk_score, 100.0)

    risk_score = round(risk_score, 2)

    # ---------------------------------
    # Save Risk
    # ---------------------------------

    asset.risk_score = risk_score
    asset.risk_level = determine_risk_level(risk_score)

    db.commit()

    print("----------------------------------")
    print("Risk Updated")
    print("Asset:", asset.hostname)
    print("Score:", asset.risk_score)
    print("Level:", asset.risk_level)
    print("----------------------------------")