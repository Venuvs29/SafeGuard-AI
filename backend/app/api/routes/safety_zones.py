from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Camera, Department, SafetyEvent, SafetyZonePolygon, Zone
from app.services.safety_service import get_department_or_404
from app.services.zone_monitoring_service import validate_polygon_points, zone_monitor

router = APIRouter(prefix="/safety-zones", tags=["Safety Zone Monitoring"])

ZoneTypeLiteral = Literal["restricted", "danger", "warning"]
SeverityLiteral = Literal["warning", "critical", "emergency"]


class PolygonPoint(BaseModel):
    x: float
    y: float


class SafetyZoneCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    zone_type: ZoneTypeLiteral = "restricted"
    severity: SeverityLiteral = "critical"
    department_id: int
    location_zone_id: int | None = None
    camera_id: int
    polygon_points: list[PolygonPoint]
    active: bool = True


class SafetyZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    zone_type: ZoneTypeLiteral | None = None
    severity: SeverityLiteral | None = None
    department_id: int | None = None
    location_zone_id: int | None = None
    camera_id: int | None = None
    polygon_points: list[PolygonPoint] | None = None
    active: bool | None = None


class SafetyZoneRead(BaseModel):
    id: int
    name: str
    description: str
    zone_type: str
    severity: str
    department_id: int
    department_name: str = ""
    location_zone_id: int | None = None
    location_zone_name: str | None = None
    camera_id: int
    camera_code: str = ""
    camera_name: str = ""
    polygon_points: list[dict[str, float]]
    active: bool
    current_occupant_count: int = 0
    current_occupants: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


def _serialize(db: Session, sz: SafetyZonePolygon) -> dict[str, Any]:
    dept = db.get(Department, sz.department_id)
    cam = db.get(Camera, sz.camera_id)
    loc = db.get(Zone, sz.location_zone_id) if sz.location_zone_id else None
    occupants = zone_monitor.get_zone_occupants(sz.camera_id, sz.id)
    return {
        "id": sz.id,
        "name": sz.name,
        "description": sz.description,
        "zone_type": sz.zone_type,
        "severity": sz.severity,
        "department_id": sz.department_id,
        "department_name": dept.department_name if dept else "",
        "location_zone_id": sz.location_zone_id,
        "location_zone_name": loc.zone_name if loc else None,
        "camera_id": sz.camera_id,
        "camera_code": cam.camera_code if cam else "",
        "camera_name": cam.camera_name if cam else "",
        "polygon_points": sz.polygon_points,
        "active": sz.active,
        "current_occupant_count": len(occupants),
        "current_occupants": occupants,
        "created_at": sz.created_at,
        "updated_at": sz.updated_at,
    }


@router.get("/status")
def get_monitoring_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    all_zones = db.scalars(select(SafetyZonePolygon)).all()
    active_zones = [z for z in all_zones if z.active]
    total_people_inside = 0
    occupied_zone_ids = []
    for z in active_zones:
        occ = zone_monitor.get_zone_occupants(z.camera_id, z.id)
        if occ:
            occupied_zone_ids.append(z.id)
            total_people_inside += len(occ)

    recent_events = db.scalars(
        select(SafetyEvent)
        .where(SafetyEvent.source_type == "safety_zone_monitor")
        .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .limit(10)
    ).all()

    return {
        "total_safety_zones": len(all_zones),
        "active_safety_zones": len(active_zones),
        "occupied_zones": len(occupied_zone_ids),
        "total_people_inside_zones": total_people_inside,
        "total_zone_events": db.scalar(
            select(func.count(SafetyEvent.id)).where(SafetyEvent.source_type == "safety_zone_monitor")
        )
        or 0,
        "recent_events": [
            {
                "id": ev.id,
                "safety_zone_id": ev.safety_zone_id,
                "camera_id": ev.camera_id,
                "track_id": ev.track_id,
                "event_type": ev.violation_type,
                "severity": ev.severity,
                "description": ev.description,
                "created_at": ev.created_at.isoformat(),
                "metadata": ev.event_metadata,
            }
            for ev in recent_events
        ],
    }


@router.get("", response_model=list[SafetyZoneRead])
def list_safety_zones(
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    zone_type: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(SafetyZonePolygon)
    if department_id is not None:
        stmt = stmt.where(SafetyZonePolygon.department_id == department_id)
    if camera_id is not None:
        stmt = stmt.where(SafetyZonePolygon.camera_id == camera_id)
    if zone_type:
        stmt = stmt.where(SafetyZonePolygon.zone_type == zone_type)
    if active is not None:
        stmt = stmt.where(SafetyZonePolygon.active == active)
    rows = db.scalars(stmt.order_by(SafetyZonePolygon.id.desc())).all()
    return [_serialize(db, z) for z in rows]


@router.post("", response_model=SafetyZoneRead, status_code=status.HTTP_201_CREATED)
def create_safety_zone(payload: SafetyZoneCreate, db: Session = Depends(get_db)):
    get_department_or_404(db, payload.department_id)
    cam = db.get(Camera, payload.camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail=f"Camera {payload.camera_id} not found.")
    if cam.department_id != payload.department_id:
        raise HTTPException(
            status_code=400,
            detail=f"Camera '{cam.camera_code}' belongs to department {cam.department_id}, not {payload.department_id}.",
        )
    if payload.location_zone_id is not None:
        loc_z = db.get(Zone, payload.location_zone_id)
        if not loc_z:
            raise HTTPException(status_code=404, detail=f"Location zone {payload.location_zone_id} not found.")
        if loc_z.department_id != payload.department_id:
            raise HTTPException(
                status_code=400,
                detail=f"Location zone '{loc_z.zone_name}' belongs to department {loc_z.department_id}, not {payload.department_id}.",
            )

    try:
        cleaned_pts = validate_polygon_points([p.model_dump() for p in payload.polygon_points])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sz = SafetyZonePolygon(
        name=payload.name.strip(),
        description=payload.description.strip(),
        zone_type=payload.zone_type,
        severity=payload.severity,
        department_id=payload.department_id,
        location_zone_id=payload.location_zone_id or cam.zone_id,
        camera_id=payload.camera_id,
        polygon_points=cleaned_pts,
        active=payload.active,
    )
    db.add(sz)
    db.commit()
    db.refresh(sz)
    return _serialize(db, sz)


@router.get("/{safety_zone_id}", response_model=SafetyZoneRead)
def get_safety_zone(safety_zone_id: int, db: Session = Depends(get_db)):
    sz = db.get(SafetyZonePolygon, safety_zone_id)
    if not sz:
        raise HTTPException(status_code=404, detail=f"Safety zone {safety_zone_id} not found.")
    return _serialize(db, sz)


@router.put("/{safety_zone_id}", response_model=SafetyZoneRead)
def update_safety_zone(
    safety_zone_id: int,
    payload: SafetyZoneUpdate,
    db: Session = Depends(get_db),
):
    sz = db.get(SafetyZonePolygon, safety_zone_id)
    if not sz:
        raise HTTPException(status_code=404, detail=f"Safety zone {safety_zone_id} not found.")
    data = payload.model_dump(exclude_unset=True)

    old_cam_id = sz.camera_id
    next_dept = data.get("department_id", sz.department_id)
    next_cam_id = data.get("camera_id", sz.camera_id)
    get_department_or_404(db, next_dept)
    cam = db.get(Camera, next_cam_id)
    if not cam:
        raise HTTPException(status_code=404, detail=f"Camera {next_cam_id} not found.")
    if cam.department_id != next_dept:
        raise HTTPException(
            status_code=400,
            detail=f"Camera '{cam.camera_code}' belongs to department {cam.department_id}, not {next_dept}.",
        )
    if "location_zone_id" in data and data["location_zone_id"] is not None:
        loc_z = db.get(Zone, data["location_zone_id"])
        if not loc_z:
            raise HTTPException(status_code=404, detail=f"Location zone {data['location_zone_id']} not found.")
        if loc_z.department_id != next_dept:
            raise HTTPException(
                status_code=400,
                detail=f"Location zone '{loc_z.zone_name}' belongs to department {loc_z.department_id}, not {next_dept}.",
            )
    if next_cam_id != old_cam_id:
        zone_monitor.reset_zone(old_cam_id, sz.id)
    sz.department_id = next_dept
    sz.camera_id = next_cam_id

    if "polygon_points" in data and data["polygon_points"] is not None:
        try:
            sz.polygon_points = validate_polygon_points(data["polygon_points"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        zone_monitor.reset_zone(sz.camera_id, sz.id)

    if "name" in data and data["name"] is not None:
        sz.name = data["name"].strip()
    if "description" in data and data["description"] is not None:
        sz.description = data["description"].strip()
    if "zone_type" in data and data["zone_type"] is not None:
        sz.zone_type = data["zone_type"]
    if "severity" in data and data["severity"] is not None:
        sz.severity = data["severity"]
    if "location_zone_id" in data:
        sz.location_zone_id = data["location_zone_id"]
    if "active" in data and data["active"] is not None:
        sz.active = data["active"]
        if not sz.active:
            zone_monitor.reset_zone(sz.camera_id, sz.id)

    sz.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(sz)
    return _serialize(db, sz)


@router.delete("/{safety_zone_id}")
def delete_or_deactivate_safety_zone(
    safety_zone_id: int,
    deactivate: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    sz = db.get(SafetyZonePolygon, safety_zone_id)
    if not sz:
        raise HTTPException(status_code=404, detail=f"Safety zone {safety_zone_id} not found.")
    zone_monitor.reset_zone(sz.camera_id, sz.id)
    if deactivate:
        sz.active = False
        sz.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"id": sz.id, "active": False, "deactivated": True}
    db.delete(sz)
    db.commit()
    return {"id": safety_zone_id, "deleted": True}


@router.get("/{safety_zone_id}/occupants")
def get_safety_zone_occupants(safety_zone_id: int, db: Session = Depends(get_db)):
    sz = db.get(SafetyZonePolygon, safety_zone_id)
    if not sz:
        raise HTTPException(status_code=404, detail=f"Safety zone {safety_zone_id} not found.")
    occupants = zone_monitor.get_zone_occupants(sz.camera_id, sz.id)
    return {
        "safety_zone_id": sz.id,
        "name": sz.name,
        "camera_id": sz.camera_id,
        "count": len(occupants),
        "occupants": occupants,
    }


@router.get("/{safety_zone_id}/history")
def get_safety_zone_history(
    safety_zone_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    sz = db.get(SafetyZonePolygon, safety_zone_id)
    if not sz:
        raise HTTPException(status_code=404, detail=f"Safety zone {safety_zone_id} not found.")
    rows = db.scalars(
        select(SafetyEvent)
        .where(SafetyEvent.safety_zone_id == sz.id)
        .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": ev.id,
            "safety_zone_id": ev.safety_zone_id,
            "camera_id": ev.camera_id,
            "track_id": ev.track_id,
            "worker_id": ev.worker_id,
            "event_type": ev.violation_type,
            "severity": ev.severity,
            "description": ev.description,
            "status": ev.status,
            "metadata": ev.event_metadata,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in rows
    ]
