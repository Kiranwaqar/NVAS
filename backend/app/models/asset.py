from sqlalchemy import Column, Integer, String, DateTime, Float
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database.base import Base


class Asset(Base):
    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, index=True)
    ip_address = Column(
        String,
        nullable=False,
        unique=True,
        index=True
    )
    hostname = Column(String)
    os = Column(String)

    host_status = Column(String)
    mac_address = Column(String)
    vendor = Column(String)
    scan_type = Column(String)

    last_seen = Column(DateTime, default=datetime.utcnow)

    # Summary of the asset's vulnerabilities, kept up to date by
    # services/asset_summary_service.py. No formula is involved:
    # - highest_cvss: the highest CVSS base score among its vulnerabilities
    #   (None when it has none).
    # - highest_severity: the most severe CVSS qualitative rating among them
    #   (CRITICAL, HIGH, MEDIUM, LOW, or NONE), as NVD assigned it.
    # - known_exploited_count: how many are in CISA's Known Exploited
    #   Vulnerabilities catalog.
    highest_cvss = Column(Float, nullable=True)
    highest_severity = Column(String, default="NONE")
    known_exploited_count = Column(Integer, default=0)

    ports = relationship("Port", back_populates="asset", cascade="all, delete-orphan")
    vulnerabilities = relationship("Vulnerability", back_populates="asset", cascade="all, delete-orphan")