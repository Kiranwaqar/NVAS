import logging
import os
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from app.database.base import Base
from app.database.db import engine

# Import models so SQLAlchemy registers them
from app.models.asset import Asset
from app.models.port import Port
from app.models.vulnerability import Vulnerability
from app.models.scan_log import ScanLog
from app.models.user import User
from app.models.cpe_cache import CpeLookupCache
from app.models.scheduled_scan import ScheduledScan
from app.routes.scan import router as scan_router
from app.routes.assets import router as asset_router
from app.routes.scan_logs import router as scan_logs_router
from app.routes.reports import router as reports_router
from app.routes.auth import router as auth_router
from app.routes.dashboard import router as dashboard_router
from app.routes import vulnerabilities
from app.routes.asset_details import router as asset_details_router
from app.routes.exploit_prediction import router as exploit_prediction_router
from app.routes.scheduled_scans import router as scheduled_scans_router
from app.routes.search import router as search_router
from app.services.scheduler_service import start_scheduler
from app.services.scanner import fail_interrupted_scans
from app.services.exploit_prediction_service import load_model
from app.database.db import SessionLocal
from app.services.errors import validation_exception_handler

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        # Default: the frontend dev server (frontend/vite.config.ts runs it on 8080).
        "CORS_ORIGINS", "http://localhost:8080"
    ).split(",")
    if origin.strip()
]

app = FastAPI(title="NVAS API")
Base.metadata.create_all(bind=engine)

# 422 responses say what was wrong without sending the rejected value back
# (for the sign-up form, that value is the password).
app.add_exception_handler(RequestValidationError, validation_exception_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the frontend read the report filename the API suggests.
    expose_headers=["Content-Disposition"],
)

app.include_router(scan_router)
app.include_router(asset_router)
app.include_router(scan_logs_router)
app.include_router(reports_router)
app.include_router(auth_router)
app.include_router(vulnerabilities.router)
app.include_router(dashboard_router)
app.include_router(asset_details_router)
app.include_router(exploit_prediction_router)
app.include_router(scheduled_scans_router)
app.include_router(search_router)


@app.on_event("startup")
def on_startup():
    # No scan survives a restart, so any still "pending"/"running" was cut off.
    db = SessionLocal()
    try:
        fail_interrupted_scans(db)
    finally:
        db.close()
    start_scheduler()
    # Load the AI model now, so the first page to use it doesn't wait several seconds.
    load_model()


@app.get("/")
def root():
    return {"message": "Scanvas Running"}
