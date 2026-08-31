from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ScanLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target: str
    status: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
