from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ip_address: str
    hostname: str | None = None
    os: str | None = None
    host_status: str | None = None
    mac_address: str | None = None
    vendor: str | None = None
    scan_type: str | None = None
    last_seen: datetime | None = None
    risk_score: float | None = None
    risk_level: str | None = None
