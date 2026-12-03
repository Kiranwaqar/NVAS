"""Shared helpers: a throwaway in-memory SQLite database with every table."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base

# Import every model so relationships resolve and all tables are created.
from app.models import asset, cpe_cache, port, scan_log, scheduled_scan, user, vulnerability  # noqa: F401


def make_test_sessionmaker():
    """A session factory bound to a fresh in-memory database.

    Every session from the same factory sees the same data (StaticPool keeps
    one shared connection), so code that opens its own sessions — the scanner
    and the scheduler call SessionLocal() — can be pointed at it with
    `patch("...SessionLocal", factory)`.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


def make_test_session():
    return make_test_sessionmaker()()
