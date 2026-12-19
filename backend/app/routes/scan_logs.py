from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.scan_log import ScanLog
from app.services.auth import get_current_user
from app.schemas.scan_log import ScanLogResponse

router = APIRouter(dependencies=[Depends(get_current_user)])

@router.get("/scan-history", response_model=list[ScanLogResponse])
def get_scan_history(db: Session = Depends(get_db)):
    scans = db.query(ScanLog).all()
    return scans


@router.get("/scan-status/{scan_id}")
def get_scan_status(scan_id: int, db: Session = Depends(get_db)):
    scan = db.query(ScanLog).filter(ScanLog.id == scan_id).first()

    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    return scan
