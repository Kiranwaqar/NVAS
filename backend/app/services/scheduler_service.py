import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from app.database.db import SessionLocal
from app.models.scan_log import ScanLog
from app.models.scheduled_scan import ScheduledScan
from app.services.scanner import scan_target

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def _job_id(scheduled_scan_id: int) -> str:
    return f"scheduled_scan_{scheduled_scan_id}"


def _run_scheduled_scan(scheduled_scan_id: int):
    """Creates a fresh ScanLog and runs a scan, exactly like a manual scan."""

    db = SessionLocal()
    try:
        scheduled = (
            db.query(ScheduledScan)
            .filter(ScheduledScan.id == scheduled_scan_id)
            .first()
        )

        if not scheduled or not scheduled.enabled:
            return

        target = scheduled.target
        scan_type = scheduled.scan_type

        scan_log = ScanLog(target=target, status="pending")
        db.add(scan_log)
        db.commit()
        db.refresh(scan_log)
        scan_id = scan_log.id

        scheduled.last_run_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()

    logger.info(
        "Running scheduled scan %s (scan_id=%s) for target %s",
        scheduled_scan_id, scan_id, target
    )
    scan_target(scan_id, target, scan_type)


def register_job(scheduled_scan_id: int, interval_minutes: int):
    scheduler.add_job(
        _run_scheduled_scan,
        "interval",
        minutes=interval_minutes,
        args=[scheduled_scan_id],
        id=_job_id(scheduled_scan_id),
        replace_existing=True,
    )


def unregister_job(scheduled_scan_id: int):
    job = scheduler.get_job(_job_id(scheduled_scan_id))
    if job:
        scheduler.remove_job(_job_id(scheduled_scan_id))


def get_next_run_time(scheduled_scan_id: int):
    job = scheduler.get_job(_job_id(scheduled_scan_id))
    return job.next_run_time if job else None


def start_scheduler():
    """Loads all enabled scheduled scans and starts the in-process scheduler."""

    if scheduler.running:
        return

    db = SessionLocal()
    try:
        enabled_scans = (
            db.query(ScheduledScan)
            .filter(ScheduledScan.enabled.is_(True))
            .all()
        )
        for scheduled in enabled_scans:
            register_job(scheduled.id, scheduled.interval_minutes)
    finally:
        db.close()

    scheduler.start()
    logger.info("Scan scheduler started")
