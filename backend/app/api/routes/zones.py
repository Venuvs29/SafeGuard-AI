from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Camera, Department, SafetyEvent, Worker, Zone
from app.schemas.safety import PaginatedResponse, ZoneCreate, ZoneRead, ZoneUpdate
from app.services.safety_service import (
    CLOSED_EVENT_STATUSES,
    get_department_or_404,
    get_required_ppe_for_zone,
    get_zone_or_404,
    highest_status,
)

router = APIRouter(prefix="/zones", tags=["Zones"])


def _serialize_zone(db: Session, zone: Zone) -> dict:
    dept = db.get(Department, zone.department_id)
    camera_count = db.scalar(select(func.count(Camera.id)).where(Camera.zone_id == zone.id)) or 0
    worker_count = db.scalar(select(func.count(Worker.id)).where(Worker.zone_id == zone.id)) or 0
    open_events = db.scalars(
        select(SafetyEvent).where(
            SafetyEvent.zone_id == zone.id,
            SafetyEvent.status.notin_(CLOSED_EVENT_STATUSES),
        )
    ).all()
    return {
        "id": zone.id,
        "zone_code": zone.zone_code,
        "zone_name": zone.zone_name,
        "department_id": zone.department_id,
        "department_name": dept.department_name if dept else "",
        "description": zone.description,
        "zone_type": zone.zone_type,
        "zone_configuration": zone.zone_configuration or {},
        "camera_count": camera_count,
        "worker_count": worker_count,
        "required_ppe": get_required_ppe_for_zone(db, zone.id),
        "safety_status": highest_status(open_events),
        "created_at": zone.created_at,
    }


@router.get("", response_model=PaginatedResponse[ZoneRead])
def list_zones(
    department_id: int | None = Query(default=None),
    zone_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Zone)
    if department_id is not None:
        stmt = stmt.where(Zone.department_id == department_id)
    if zone_type:
        stmt = stmt.where(Zone.zone_type == zone_type)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Zone.zone_name.ilike(like),
                Zone.zone_code.ilike(like),
                Zone.description.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Zone.department_id.asc(), Zone.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_serialize_zone(db, z) for z in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", response_model=ZoneRead, status_code=status.HTTP_201_CREATED)
def create_zone(payload: ZoneCreate, db: Session = Depends(get_db)):
    get_department_or_404(db, payload.department_id)
    zone = Zone(
        zone_code=payload.zone_code.strip().upper(),
        zone_name=payload.zone_name.strip(),
        department_id=payload.department_id,
        description=payload.description.strip(),
        zone_type=payload.zone_type.strip(),
        zone_configuration=payload.zone_configuration,
    )
    db.add(zone)
    try:
        db.commit()
        db.refresh(zone)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Zone code already exists or references are invalid.",
        ) from exc
    return _serialize_zone(db, zone)


@router.put("/{zone_id}", response_model=ZoneRead)
def update_zone(zone_id: int, payload: ZoneUpdate, db: Session = Depends(get_db)):
    zone = get_zone_or_404(db, zone_id)
    data = payload.model_dump(exclude_unset=True)
    if "department_id" in data and data["department_id"] is not None:
        get_department_or_404(db, data["department_id"])
        zone.department_id = data["department_id"]
    if "zone_code" in data and data["zone_code"] is not None:
        zone.zone_code = data["zone_code"].strip().upper()
    if "zone_name" in data and data["zone_name"] is not None:
        zone.zone_name = data["zone_name"].strip()
    if "description" in data and data["description"] is not None:
        zone.description = data["description"].strip()
    if "zone_type" in data and data["zone_type"] is not None:
        zone.zone_type = data["zone_type"].strip()
    if "zone_configuration" in data and data["zone_configuration"] is not None:
        zone.zone_configuration = data["zone_configuration"]
    try:
        db.commit()
        db.refresh(zone)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Zone code conflicts with an existing zone.",
        ) from exc
    return _serialize_zone(db, zone)


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_zone(zone_id: int, db: Session = Depends(get_db)):
    zone = get_zone_or_404(db, zone_id)
    try:
        db.delete(zone)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete zone while cameras, workers, or events reference it.",
        ) from exc
