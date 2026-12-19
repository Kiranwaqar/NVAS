from sqlalchemy.orm import Session

from app.models.asset import Asset


def get_asset_details(db: Session, asset_id: int):
    """
    Returns complete information about an asset,
    including ports, vulnerabilities, and a summary of its findings.
    """

    asset = (
        db.query(Asset)
        .filter(Asset.id == asset_id)
        .first()
    )

    if not asset:
        return None

    ports = asset.ports

    # Known-exploited (CISA KEV) first, as BOD 22-01 prioritises them, then by CVSS.
    vulnerabilities = sorted(
        asset.vulnerabilities,
        key=lambda vuln: (vuln.known_exploited, vuln.cvss_score or 0),
        reverse=True,
    )


    # Vulnerability severity summary
    critical = 0
    high = 0
    medium = 0
    low = 0

    for vuln in vulnerabilities:

        if vuln.severity == "CRITICAL":
            critical += 1

        elif vuln.severity == "HIGH":
            high += 1

        elif vuln.severity == "MEDIUM":
            medium += 1

        elif vuln.severity == "LOW":
            low += 1


    return {
        "id": asset.id,
        "ip_address": asset.ip_address,
        "hostname": asset.hostname,
        "os": asset.os,
        "host_status": asset.host_status,
        "mac_address": asset.mac_address,
        "vendor": asset.vendor,
        "scan_type": asset.scan_type,
        "last_seen": asset.last_seen,

        "highest_cvss": asset.highest_cvss,
        "highest_severity": asset.highest_severity,
        "known_exploited_count": asset.known_exploited_count,


        "summary": {
            "open_ports": len(ports),
            "vulnerabilities": len(vulnerabilities),
            "critical": critical,
            "high": high,
            "medium": medium,
            "low": low
        },


        "ports": [
            {
                "id": port.id,
                "port": port.port_number,
                "service": port.service,
                "state": port.state
            }
            for port in ports
        ],


        "vulnerabilities": [
            {
                "id": vuln.id,
                "cve": vuln.cve_id,
                "product": vuln.product,
                "version": vuln.version,
                "severity": vuln.severity,
                "cvss": vuln.cvss_score,
                "epss": vuln.epss_score,
                "epss_percentile": vuln.epss_percentile,
                "known_exploited": vuln.known_exploited,
                "kev_date_added": vuln.kev_date_added,
                "cvss3_vector": vuln.cvss3_vector,
                "cvss2_vector": vuln.cvss2_vector,
                "cwe_id": vuln.cwe_id,
                "description": vuln.description,
                "published": vuln.published_date,
                "port_id": vuln.port_id
            }
            for vuln in vulnerabilities
        ]
    }