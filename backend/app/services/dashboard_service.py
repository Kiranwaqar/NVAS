from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.asset import Asset
from app.models.port import Port
from app.models.vulnerability import Vulnerability


def get_dashboard_summary(db: Session):
    """
    Returns high-level dashboard statistics.
    """

    total_assets = db.query(Asset).count()

    active_assets = (
        db.query(Asset)
        .filter(Asset.host_status == "up")
        .count()
    )

    total_ports = db.query(Port).count()

    total_vulnerabilities = db.query(Vulnerability).count()

    critical = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "CRITICAL")
        .count()
    )

    high = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "HIGH")
        .count()
    )

    medium = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "MEDIUM")
        .count()
    )

    low = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "LOW")
        .count()
    )

    known_exploited = (
        db.query(Vulnerability)
        .filter(Vulnerability.kev_date_added.isnot(None))
        .count()
    )

    return {
        "total_assets": total_assets,
        "known_exploited_vulnerabilities": known_exploited,
        "active_assets": active_assets,
        "total_ports": total_ports,
        "total_vulnerabilities": total_vulnerabilities,
        "severity": {
            "critical": critical,
            "high": high,
            "medium": medium,
            "low": low
        }
    }


def get_top_vulnerabilities(db: Session, limit: int = 10):
    """
    Vulnerabilities in remediation priority order: known-exploited (CISA KEV)
    first, as BOD 22-01 prioritises them, then by CVSS base score.
    """

    vulnerabilities = (
        db.query(Vulnerability)
        .order_by(
            Vulnerability.kev_date_added.is_(None),
            Vulnerability.cvss_score.desc().nulls_last(),
        )
        .limit(limit)
        .all()
    )

    return [
        {
            "cve": vuln.cve_id,
            "severity": vuln.severity,
            "cvss": vuln.cvss_score,
            "epss": vuln.epss_score,
            "epss_percentile": vuln.epss_percentile,
            "known_exploited": vuln.known_exploited,
            "product": vuln.product,
            "version": vuln.version,
            "published": vuln.published_date
        }
        for vuln in vulnerabilities
    ]


def get_top_vendors(db: Session):
    """
    Most common vendors.
    """

    vendors = (
        db.query(
            Asset.vendor,
            func.count(Asset.id).label("count")
        )
        .group_by(Asset.vendor)
        .order_by(func.count(Asset.id).desc())
        .all()
    )

    return [
        {
            "vendor": vendor if vendor else "Unknown",
            "count": count
        }
        for vendor, count in vendors
    ]


def get_top_operating_systems(db: Session):
    """
    Most common operating systems.
    """

    operating_systems = (
        db.query(
            Asset.os,
            func.count(Asset.id).label("count")
        )
        .group_by(Asset.os)
        .order_by(func.count(Asset.id).desc())
        .all()
    )

    return [
        {
            "os": os_name if os_name else "Unknown",
            "count": count
        }
        for os_name, count in operating_systems
    ]


def get_asset_severity_distribution(db: Session):
    """
    Number of assets by their most severe finding (CVSS qualitative rating).
    """

    counts = dict(
        db.query(Asset.highest_severity, func.count(Asset.id))
        .group_by(Asset.highest_severity)
        .all()
    )

    return {
        level: counts.get(level, 0)
        for level in ("NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL")
    }


def get_priority_assets(db: Session, limit: int = 10):
    """
    Assets in remediation priority order: those with known-exploited (CISA KEV)
    vulnerabilities first, as BOD 22-01 prioritises them, then by highest CVSS.
    """

    assets = (
        db.query(Asset)
        .filter(Asset.highest_cvss.isnot(None))
        .order_by(
            func.coalesce(Asset.known_exploited_count, 0).desc(),
            Asset.highest_cvss.desc().nulls_last(),
        )
        .limit(limit)
        .all()
    )

    return [
        {
            "id": asset.id,
            "hostname": asset.hostname,
            "ip_address": asset.ip_address,
            "highest_cvss": asset.highest_cvss,
            "highest_severity": asset.highest_severity,
            "known_exploited_count": asset.known_exploited_count or 0,
        }
        for asset in assets
    ]


def get_vulnerability_statistics(db: Session):
    """
    Returns overall vulnerability statistics.
    """

    total = db.query(Vulnerability).count()

    critical = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "CRITICAL")
        .count()
    )

    high = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "HIGH")
        .count()
    )

    medium = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "MEDIUM")
        .count()
    )

    low = (
        db.query(Vulnerability)
        .filter(Vulnerability.severity == "LOW")
        .count()
    )

    average_cvss = (
        db.query(func.avg(Vulnerability.cvss_score))
        .scalar()
        or 0
    )

    average_epss = (
        db.query(func.avg(Vulnerability.epss_score))
        .scalar()
        or 0
    )

    return {
        "total": total,
        "critical": critical,
        "high": high,
        "medium": medium,
        "low": low,
        "average_cvss": round(average_cvss, 2),
        "average_epss": round(average_epss, 4)
    }
    
    
#trends
def get_vulnerability_trends(db: Session):
    """
    Returns the number of vulnerabilities discovered each month.

    Grouped in Python rather than with a database-specific date-truncation
    function (e.g. Postgres' date_trunc), so this works the same on both
    SQLite (local development) and Postgres (production).
    """

    created_dates = (
        db.query(Vulnerability.created_at)
        .filter(Vulnerability.created_at.isnot(None))
        .all()
    )

    counts = {}
    for (created_at,) in created_dates:
        month = created_at.strftime("%Y-%m")
        counts[month] = counts.get(month, 0) + 1

    return [
        {"month": month, "count": count}
        for month, count in sorted(counts.items())
    ]
    
    
    
def get_top_exploitable_vulnerabilities(db: Session, limit: int = 10):
    """
    Returns vulnerabilities with highest exploitation probability
    based on EPSS score.
    """

    vulnerabilities = (
        db.query(Vulnerability)
        .filter(
            Vulnerability.epss_score.isnot(None)
        )
        .order_by(
            Vulnerability.epss_score.desc().nulls_last()
        )
        .limit(limit)
        .all()
    )

    return [
        {
            "cve": vuln.cve_id,
            "severity": vuln.severity,
            "cvss": vuln.cvss_score,
            "epss": vuln.epss_score,
            "epss_percentile": vuln.epss_percentile,
            "product": vuln.product,
            "version": vuln.version,
            "asset_id": vuln.asset_id
        }
        for vuln in vulnerabilities
    ]
    
    
    
def get_vendor_risk_analytics(db: Session):
    """
    Returns vulnerability risk statistics grouped by vendor.
    """

    results = (
        db.query(
            Asset.vendor,
            func.count(Vulnerability.id).label("vulnerability_count"),
            func.avg(Vulnerability.cvss_score).label("average_cvss"),
            func.avg(Vulnerability.epss_score).label("average_epss")
        )
        .join(
            Vulnerability,
            Vulnerability.asset_id == Asset.id
        )
        .group_by(
            Asset.vendor
        )
        .all()
    )

    return [
        {
            "vendor": vendor if vendor else "Unknown",
            "vulnerabilities": vulnerability_count,
            "average_cvss": round(float(avg_cvss), 2) if avg_cvss else 0,
            "average_epss": round(float(avg_epss), 4) if avg_epss else 0
        }
        for vendor, vulnerability_count, avg_cvss, avg_epss in results
    ]
    
    
def get_most_vulnerable_assets(db: Session, limit: int = 10):
    """
    Returns assets with highest number of vulnerabilities.
    """

    results = (
        db.query(
            Asset.id,
            Asset.hostname,
            Asset.ip_address,
            func.count(Vulnerability.id).label("vulnerability_count")
        )
        .join(
            Vulnerability,
            Vulnerability.asset_id == Asset.id
        )
        .group_by(
            Asset.id,
            Asset.hostname,
            Asset.ip_address
        )
        .order_by(
            func.count(Vulnerability.id).desc()
        )
        .limit(limit)
        .all()
    )

    return [
        {
            "id": asset_id,
            "hostname": hostname,
            "ip_address": ip_address,
            "vulnerability_count": count
        }
        for asset_id, hostname, ip_address, count in results
    ]