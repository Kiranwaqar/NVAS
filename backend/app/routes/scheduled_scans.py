from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.scheduled_scan import ScheduledScan
from app.models.user import User
from app.services.auth import admin_required, get_current_user
from app.services.scanner import SCAN_MODES
from app.services.scheduler_service import get_next_run_time, register_job, unregister_job
from app.services.validator import validate_target

router = APIRouter(
    prefix="/scheduled-scans",
    tags=["Scheduled Scans"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/")
def create_scheduled_scan(
    target: str = Query(...),
    interval_minutes: int = Query(..., ge=1),
    scan_type: str = Query("standard", description=f"One of: {', '.join(SCAN_MODES)}"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admin_required(current_user)

    if scan_type not in SCAN_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scan_type. Must be one of: {', '.join(SCAN_MODES)}",
        )

    validate_target(target)

    scheduled = ScheduledScan(
        target=target,
        scan_type=scan_type,
        interval_minutes=interval_minutes,
        enabled=True,
        created_by=current_user.id,
    )

    db.add(scheduled)
    db.commit()
    db.refresh(scheduled)

    register_job(scheduled.id, interval_minutes)

    return {"message": "Scheduled scan created", "id": scheduled.id}


@router.get("/")
def list_scheduled_scans(db: Session = Depends(get_db)):
    scans = db.query(ScheduledScan).all()

    return [
        {
            "id": scan.id,
            "target": scan.target,
            "scan_type": scan.scan_type,
            "interval_minutes": scan.interval_minutes,
            "enabled": scan.enabled,
            "last_run_at": scan.last_run_at,
            "next_run_at": get_next_run_time(scan.id),
        }
        for scan in scans
    ]


@router.delete("/{scheduled_scan_id}")
def delete_scheduled_scan(
    scheduled_scan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admin_required(current_user)

    scheduled = (
        db.query(ScheduledScan)
        .filter(ScheduledScan.id == scheduled_scan_id)
        .first()
    )

    if not scheduled:
        raise HTTPException(status_code=404, detail="Scheduled scan not found")

    unregister_job(scheduled.id)
    db.delete(scheduled)
    db.commit()

    return {"message": "Scheduled scan deleted"}
