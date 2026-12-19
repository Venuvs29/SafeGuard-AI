from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Alert, Camera, Department, SafetyEvent, Worker, Zone
from app.services.incident_service import incident_service

router = APIRouter(prefix="/incidents", tags=["Incidents"])


class DismissRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class StatusActionNote(BaseModel):
    note: str = Field(default="", max_length=500)


def _serialize_incident(db: Session, ev: SafetyEvent) -> dict[str, Any]:
    dept = db.get(Department, ev.department_id)
    zone = db.get(Zone, ev.zone_id)
    worker = db.get(Worker, ev.worker_id) if ev.worker_id else None
    cam = db.get(Camera, ev.camera_id) if ev.camera_id else None
    return {
        "id": ev.id,
        "code": f"INC-{ev.id:04d}",
        "title": ev.title or ev.violation_type.replace("_", " ").title(),
        "description": ev.description,
        "category": ev.category or "general",
        "violation_type": ev.violation_type,
        "severity": ev.severity,
        "status": ev.status,
        "source_type": ev.source_type,
        "camera_id": ev.camera_id,
        "camera_code": cam.camera_code if cam else None,
        "camera_name": cam.camera_name if cam else None,
        "department_id": ev.department_id,
        "department_name": dept.department_name if dept else "",
        "zone_id": ev.zone_id,
        "zone_name": zone.zone_name if zone else "",
        "safety_zone_id": ev.safety_zone_id,
        "track_id": ev.track_id,
        "worker_id": ev.worker_id,
        "worker_code": worker.worker_code if worker else None,
        "worker_name": worker.name if worker else None,
        "confidence": ev.confidence,
        "event_metadata": ev.event_metadata or {},
        "dismissal_reason": ev.dismissal_reason,
        "status_history": ev.status_history or [],
        "created_at": ev.created_at.isoformat(),
        "acknowledged_at": ev.acknowledged_at.isoformat() if ev.acknowledged_at else None,
        "resolved_at": ev.resolved_at.isoformat() if ev.resolved_at else None,
    }


@router.get("/statistics")
def get_incident_statistics(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(SafetyEvent)).all()
    unread_alerts = db.scalar(select(func.count(Alert.id)).where(Alert.is_read.is_(False))) or 0

    by_status: dict[str, int] = {
        "open": 0,
        "acknowledged": 0,
        "investigating": 0,
        "resolved": 0,
        "dismissed": 0,
    }
    by_severity: dict[str, int] = {"warning": 0, "critical": 0, "emergency": 0}
    by_category: dict[str, int] = {}

    for ev in rows:
        by_status[ev.status] = by_status.get(ev.status, 0) + 1
        by_severity[ev.severity] = by_severity.get(ev.severity, 0) + 1
        cat = ev.category or "general"
        by_category[cat] = by_category.get(cat, 0) + 1

    active_critical = sum(
        1
        for ev in rows
        if ev.severity in {"critical", "emergency"} and ev.status not in {"resolved", "dismissed"}
    )

    return {
        "total_incidents": len(rows),
        "open_incidents": by_status["open"],
        "acknowledged_incidents": by_status["acknowledged"],
        "investigating_incidents": by_status["investigating"],
        "resolved_incidents": by_status["resolved"],
        "dismissed_incidents": by_status["dismissed"],
        "critical_incidents": active_critical,
        "by_severity": by_severity,
        "by_category": by_category,
        "unread_alerts": unread_alerts,
    }


@router.get("")
def list_incidents(
    department_id: int | None = Query(default=None),
    zone_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    safety_zone_id: int | None = Query(default=None),
    track_id: int | None = Query(default=None),
    category: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    inc_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(SafetyEvent)
    if department_id is not None:
        stmt = stmt.where(SafetyEvent.department_id == department_id)
    if zone_id is not None:
        stmt = stmt.where(SafetyEvent.zone_id == zone_id)
    if camera_id is not None:
        stmt = stmt.where(SafetyEvent.camera_id == camera_id)
    if safety_zone_id is not None:
        stmt = stmt.where(SafetyEvent.safety_zone_id == safety_zone_id)
    if track_id is not None:
        stmt = stmt.where(SafetyEvent.track_id == track_id)
    if category:
        stmt = stmt.where(SafetyEvent.category == category)
    if severity:
        stmt = stmt.where(SafetyEvent.severity == severity)
    if inc_status:
        stmt = stmt.where(SafetyEvent.status == inc_status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                SafetyEvent.description.ilike(like),
                SafetyEvent.title.ilike(like),
                SafetyEvent.violation_type.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_serialize_incident(db, ev) for ev in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    ev = db.get(SafetyEvent, incident_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    return _serialize_incident(db, ev)


@router.post("/{incident_id}/acknowledge")
def acknowledge_incident(
    incident_id: int,
    payload: StatusActionNote | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ev = db.get(SafetyEvent, incident_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    note = payload.note if payload else "Acknowledged by operator."
    updated = incident_service.transition_status(db, ev, "acknowledged", note=note)
    return _serialize_incident(db, updated)


@router.post("/{incident_id}/investigate")
def investigate_incident(
    incident_id: int,
    payload: StatusActionNote | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ev = db.get(SafetyEvent, incident_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    note = payload.note if payload else "Investigation started."
    updated = incident_service.transition_status(db, ev, "investigating", note=note)
    return _serialize_incident(db, updated)


@router.post("/{incident_id}/resolve")
def resolve_incident(
    incident_id: int,
    payload: StatusActionNote | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ev = db.get(SafetyEvent, incident_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    note = payload.note if payload else "Resolved by operator."
    updated = incident_service.transition_status(db, ev, "resolved", note=note)
    return _serialize_incident(db, updated)


@router.post("/{incident_id}/dismiss")
def dismiss_incident(
    incident_id: int,
    payload: DismissRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ev = db.get(SafetyEvent, incident_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found.")
    updated = incident_service.transition_status(db, ev, "dismissed", note=payload.reason)
    return _serialize_incident(db, updated)
