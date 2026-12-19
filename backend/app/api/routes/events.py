from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Alert, Camera, Department, SafetyEvent, Worker, Zone
from app.schemas.safety import (
    AlertRead,
    PaginatedResponse,
    SafetyEventCreate,
    SafetyEventRead,
    SafetyEventUpdate,
)
from app.services.safety_service import validate_zone_belongs_to_department

router = APIRouter(tags=["Events & Alerts"])


def _serialize_event(db: Session, ev: SafetyEvent) -> dict:
    dept = db.get(Department, ev.department_id)
    zone = db.get(Zone, ev.zone_id)
    worker = db.get(Worker, ev.worker_id) if ev.worker_id else None
    camera = db.get(Camera, ev.camera_id) if ev.camera_id else None
    return {
        "id": ev.id,
        "worker_id": ev.worker_id,
        "worker_code": worker.worker_code if worker else None,
        "worker_name": worker.name if worker else None,
        "camera_id": ev.camera_id,
        "camera_code": camera.camera_code if camera else None,
        "camera_name": camera.camera_name if camera else None,
        "department_id": ev.department_id,
        "department_name": dept.department_name if dept else "",
        "zone_id": ev.zone_id,
        "zone_name": zone.zone_name if zone else "",
        "violation_type": ev.violation_type,
        "severity": ev.severity,
        "description": ev.description,
        "status": ev.status,
        "source_type": ev.source_type,
        "created_at": ev.created_at,
        "resolved_at": ev.resolved_at,
    }


@router.get("/events", response_model=PaginatedResponse[SafetyEventRead])
def list_events(
    department_id: int | None = Query(default=None),
    zone_id: int | None = Query(default=None),
    safety_zone_id: int | None = Query(default=None),
    track_id: int | None = Query(default=None),
    violation_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    event_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(SafetyEvent)
    if department_id is not None:
        stmt = stmt.where(SafetyEvent.department_id == department_id)
    if zone_id is not None:
        stmt = stmt.where(SafetyEvent.zone_id == zone_id)
    if safety_zone_id is not None:
        stmt = stmt.where(SafetyEvent.safety_zone_id == safety_zone_id)
    if track_id is not None:
        stmt = stmt.where(SafetyEvent.track_id == track_id)
    if violation_type:
        stmt = stmt.where(SafetyEvent.violation_type == violation_type)
    if severity:
        stmt = stmt.where(SafetyEvent.severity == severity)
    if event_status:
        stmt = stmt.where(SafetyEvent.status == event_status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(SafetyEvent.description.ilike(like), SafetyEvent.violation_type.ilike(like))
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_serialize_event(db, ev) for ev in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/events", response_model=SafetyEventRead, status_code=status.HTTP_201_CREATED)
def create_event(payload: SafetyEventCreate, db: Session = Depends(get_db)):
    validate_zone_belongs_to_department(db, payload.department_id, payload.zone_id)
    if payload.worker_id is not None and not db.get(Worker, payload.worker_id):
        raise HTTPException(status_code=404, detail=f"Worker {payload.worker_id} not found.")
    if payload.camera_id is not None and not db.get(Camera, payload.camera_id):
        raise HTTPException(status_code=404, detail=f"Camera {payload.camera_id} not found.")
    ev = SafetyEvent(
        worker_id=payload.worker_id,
        camera_id=payload.camera_id,
        department_id=payload.department_id,
        zone_id=payload.zone_id,
        violation_type=payload.violation_type.strip(),
        severity=payload.severity,
        description=payload.description.strip(),
        status=payload.status,
        source_type=payload.source_type.strip(),
        resolved_at=(
            datetime.now(timezone.utc) if payload.status in {"resolved", "dismissed"} else None
        ),
    )
    db.add(ev)
    db.flush()
    db.add(
        Alert(
            event_id=ev.id,
            message=ev.description,
            alert_type=ev.severity,
            acknowledged=(ev.status != "open"),
        )
    )
    db.commit()
    db.refresh(ev)
    return _serialize_event(db, ev)


@router.put("/events/{event_id}", response_model=SafetyEventRead)
def update_event(event_id: int, payload: SafetyEventUpdate, db: Session = Depends(get_db)):
    ev = db.get(SafetyEvent, event_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Safety event {event_id} not found.")
    data = payload.model_dump(exclude_unset=True)
    if "severity" in data and data["severity"] is not None:
        ev.severity = data["severity"]
    if "description" in data and data["description"] is not None:
        ev.description = data["description"].strip()
    if "status" in data and data["status"] is not None:
        ev.status = data["status"]
        if ev.status in {"resolved", "dismissed"}:
            ev.resolved_at = datetime.now(timezone.utc)
        elif ev.status in {"open", "investigating"}:
            ev.resolved_at = None
    db.commit()
    db.refresh(ev)
    return _serialize_event(db, ev)


def _serialize_alert(db: Session, alert: Alert) -> dict:
    ev = db.get(SafetyEvent, alert.event_id)
    dept = db.get(Department, ev.department_id) if ev else None
    zone = db.get(Zone, ev.zone_id) if ev else None
    return {
        "id": alert.id,
        "event_id": alert.event_id,
        "title": alert.title or (ev.title if ev else None) or alert.alert_type.title(),
        "message": alert.message,
        "alert_type": alert.alert_type,
        "is_read": bool(alert.is_read),
        "read_at": alert.read_at.isoformat() if alert.read_at else None,
        "acknowledged": bool(alert.acknowledged),
        "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        "created_at": alert.created_at,
        "department_name": dept.department_name if dept else "",
        "zone_name": zone.zone_name if zone else "",
        "violation_type": ev.violation_type if ev else "",
        "severity": ev.severity if ev else alert.alert_type,
    }


@router.get("/alerts")
def list_alerts(
    acknowledged: bool | None = Query(default=None),
    is_read: bool | None = Query(default=None),
    severity: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(Alert)
    if acknowledged is not None:
        stmt = stmt.where(Alert.acknowledged == acknowledged)
    if is_read is not None:
        stmt = stmt.where(Alert.is_read == is_read)
    if severity:
        stmt = stmt.where(Alert.alert_type == severity)
    rows = db.scalars(stmt.order_by(Alert.created_at.desc(), Alert.id.desc())).all()
    return [_serialize_alert(db, alert) for alert in rows]


@router.get("/alerts/unread-count")
def get_unread_alert_count(db: Session = Depends(get_db)) -> dict:
    unread = db.scalar(select(func.count(Alert.id)).where(Alert.is_read.is_(False))) or 0
    unack = db.scalar(select(func.count(Alert.id)).where(Alert.acknowledged.is_(False))) or 0
    return {"unread_count": unread, "unacknowledged_count": unack}


@router.post("/alerts/{alert_id}/read")
def mark_alert_read(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    alert.is_read = True
    alert.read_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(alert)
    return _serialize_alert(db, alert)


@router.post("/alerts/read-all")
def mark_all_alerts_read(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(Alert).where(Alert.is_read.is_(False))).all()
    for alert in rows:
        alert.is_read = True
        alert.read_at = now
    db.commit()
    return {"marked_read": len(rows)}


@router.post("/alerts/{alert_id}/acknowledge")
@router.put("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    now = datetime.now(timezone.utc)
    alert.acknowledged = True
    alert.acknowledged_at = now
    alert.is_read = True
    if alert.read_at is None:
        alert.read_at = now
    db.commit()
    db.refresh(alert)
    return _serialize_alert(db, alert)
