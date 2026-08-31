from pydantic import BaseModel, ConfigDict


class PortResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int | None = None
    port_number: int | None = None
    service: str | None = None
    state: str | None = None
