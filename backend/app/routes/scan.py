from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, Query
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.scan_log import ScanLog
from app.services.scanner import scan_target, SCAN_MODES
from app.services.auth import admin_required, get_current_user
from app.models.user import User
from app.services.rate_limit import check_rate_limit
from app.services.validator import validate_target

router = APIRouter()


@router.post("/scan/{target:path}")
def start_scan(
    target: str,
    background_tasks: BackgroundTasks,
    scan_type: str = Query("standard", description=f"One of: {', '.join(SCAN_MODES)}"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    admin_required(current_user)
    resolved_target = validate_target(target)
    if scan_type not in SCAN_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scan_type. Must be one of: {', '.join(SCAN_MODES)}",
        )
    check_rate_limit(current_user.username)
    scan_log = ScanLog(
        target=target,
        status="pending"
    )

    db.add(scan_log)
    db.commit()
    db.refresh(scan_log)

    background_tasks.add_task(
        scan_target,
        scan_log.id,
        resolved_target,
        scan_type,
    )

    return {
        "message": "Scan started",
        "scan_id": scan_log.id,
        "target": target,
        "scan_type": scan_type
    }

