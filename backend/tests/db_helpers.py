"""Shared helper: a throwaway in-memory SQLite database with every table."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base

# Import every model so relationships resolve and all tables are created.
from app.models import asset, cpe_cache, port, scan_log, scheduled_scan, user, vulnerability  # noqa: F401


def make_test_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()
