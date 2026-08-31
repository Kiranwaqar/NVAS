from sqlalchemy import Column, String, DateTime
from datetime import datetime
from app.database.base import Base


class CpeLookupCache(Base):
    __tablename__ = "cpe_lookup_cache"

    cpe = Column(String, primary_key=True)
    response_json = Column(String, nullable=False)
    fetched_at = Column(DateTime, default=datetime.utcnow)
