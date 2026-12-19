"""
Summarises an asset's vulnerabilities using only standard, published measures.

No risk formula or weights are applied. For each asset we record:

- highest_cvss: the highest CVSS base score among its vulnerabilities.
- highest_severity: the most severe CVSS qualitative severity rating among
  them, as NVD assigned it. The ratings are defined by FIRST in the CVSS
  v3.1 Specification, section 5 (Table 14): None 0.0, Low 0.1-3.9,
  Medium 4.0-6.9, High 7.0-8.9, Critical 9.0-10.0. (CVEs scored only
  with CVSS v2 carry NVD's v2 rating: Low, Medium or High.)
- known_exploited_count: how many of them are in CISA's Known Exploited
  Vulnerabilities (KEV) catalog, i.e. have confirmed real-world exploitation.

These are facts about the asset's findings, not a combined score: nothing
is weighted, averaged or added together. Where assets or vulnerabilities are
listed in priority order, KEV-listed ones come first, as CISA Binding
Operational Directive 22-01 requires of US federal agencies, then by CVSS.
"""

import logging

from sqlalchemy.orm import Session

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability

logger = logging.getLogger(__name__)

# CVSS qualitative severity ratings, least to most severe.
SEVERITY_ORDER = ["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


def severity_rank(severity) -> int:
    """Position of a rating in SEVERITY_ORDER; unknown values rank as NONE."""

    severity = (severity or "").upper()
    return SEVERITY_ORDER.index(severity) if severity in SEVERITY_ORDER else 0


def summarize_vulnerabilities(vulnerabilities):
    """(highest_cvss, highest_severity, known_exploited_count) for a list of vulnerabilities."""

    if not vulnerabilities:
        return None, "NONE", 0

    scores = [v.cvss_score for v in vulnerabilities if v.cvss_score is not None]
    highest_cvss = max(scores) if scores else None
    highest_severity = SEVERITY_ORDER[max(severity_rank(v.severity) for v in vulnerabilities)]
    known_exploited = sum(1 for v in vulnerabilities if v.kev_date_added)

    return highest_cvss, highest_severity, known_exploited


def update_asset_summary(asset_id: int, db: Session):
    """Recalculates and saves an asset's vulnerability summary."""

    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset:
        return

    vulnerabilities = (
        db.query(Vulnerability).filter(Vulnerability.asset_id == asset_id).all()
    )

    (
        asset.highest_cvss,
        asset.highest_severity,
        asset.known_exploited_count,
    ) = summarize_vulnerabilities(vulnerabilities)

    db.commit()

    logger.info(
        "Summary updated for asset %s: highest CVSS=%s, severity=%s, known exploited=%s",
        asset.hostname or asset.ip_address,
        asset.highest_cvss, asset.highest_severity, asset.known_exploited_count,
    )
