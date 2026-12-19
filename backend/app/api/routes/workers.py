import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Department, SafetyEvent, Task, Worker, Zone
from app.schemas.safety import PaginatedResponse, WorkerCreate, WorkerRead, WorkerUpdate
from app.services.safety_service import (
    CLOSED_EVENT_STATUSES,
    compute_score_from_events,
    get_required_ppe_for_worker,
    get_rule_map,
    highest_status,
    validate_task_belongs_to_department,
    validate_zone_belongs_to_department,
)

router = APIRouter(prefix="/workers", tags=["Workers"])


def _serialize_worker(db: Session, worker: Worker, rule_map=None) -> dict:
    if rule_map is None:
        rule_map = get_rule_map(db)
    dept = db.get(Department, worker.department_id)
    zone = db.get(Zone, worker.zone_id)
    task = db.get(Task, worker.task_id) if worker.task_id else None
    open_events = db.scalars(
        select(SafetyEvent).where(
            SafetyEvent.worker_id == worker.id,
            SafetyEvent.status.notin_(CLOSED_EVENT_STATUSES),
        )
    ).all()
    return {
        "id": worker.id,
        "worker_code": worker.worker_code,
        "name": worker.name,
        "department_id": worker.department_id,
        "department_name": dept.department_name if dept else "",
        "zone_id": worker.zone_id,
        "zone_name": zone.zone_name if zone else "",
        "task_id": worker.task_id,
        "task_name": task.task_name if task else "",
        "qr_token": worker.qr_token,
        "verification_status": worker.verification_status,
        "required_ppe": get_required_ppe_for_worker(db, worker.zone_id, worker.task_id),
        "safety_status": highest_status(open_events),
        "safety_score": compute_score_from_events(open_events, rule_map),
        "created_at": worker.created_at,
    }


@router.get("", response_model=PaginatedResponse[WorkerRead])
def list_workers(
    department_id: int | None = Query(default=None),
    zone_id: int | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Worker)
    if department_id is not None:
        stmt = stmt.where(Worker.department_id == department_id)
    if zone_id is not None:
        stmt = stmt.where(Worker.zone_id == zone_id)
    if verification_status:
        stmt = stmt.where(Worker.verification_status == verification_status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Worker.worker_code.ilike(like),
                Worker.name.ilike(like),
                Worker.qr_token.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Worker.id.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    rule_map = get_rule_map(db)
    return {
        "items": [_serialize_worker(db, w, rule_map) for w in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", response_model=WorkerRead, status_code=status.HTTP_201_CREATED)
def create_worker(payload: WorkerCreate, db: Session = Depends(get_db)):
    validate_zone_belongs_to_department(db, payload.department_id, payload.zone_id)
    validate_task_belongs_to_department(db, payload.department_id, payload.task_id)
    qr_token = payload.qr_token.strip() if payload.qr_token else f"QR-SG-{uuid.uuid4().hex[:6].upper()}"
    worker = Worker(
        worker_code=payload.worker_code.strip().upper(),
        name=payload.name.strip(),
        department_id=payload.department_id,
        zone_id=payload.zone_id,
        task_id=payload.task_id,
        qr_token=qr_token,
        verification_status=payload.verification_status,
    )
    db.add(worker)
    try:
        db.commit()
        db.refresh(worker)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Worker code or QR token already exists.",
        ) from exc
    return _serialize_worker(db, worker)


@router.put("/{worker_id}", response_model=WorkerRead)
def update_worker(worker_id: int, payload: WorkerUpdate, db: Session = Depends(get_db)):
    worker = db.get(Worker, worker_id)
    if not worker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Worker {worker_id} not found.")
    data = payload.model_dump(exclude_unset=True)
    next_dept = data.get("department_id", worker.department_id)
    next_zone = data.get("zone_id", worker.zone_id)
    next_task = data.get("task_id", worker.task_id)
    validate_zone_belongs_to_department(db, next_dept, next_zone)
    validate_task_belongs_to_department(db, next_dept, next_task)
    worker.department_id = next_dept
    worker.zone_id = next_zone
    worker.task_id = next_task
    if "worker_code" in data and data["worker_code"] is not None:
        worker.worker_code = data["worker_code"].strip().upper()
    if "name" in data and data["name"] is not None:
        worker.name = data["name"].strip()
    if "qr_token" in data and data["qr_token"] is not None:
        worker.qr_token = data["qr_token"].strip()
    if "verification_status" in data and data["verification_status"] is not None:
        worker.verification_status = data["verification_status"]
    try:
        db.commit()
        db.refresh(worker)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Worker code or QR token conflicts with another worker.",
        ) from exc
    return _serialize_worker(db, worker)


@router.delete("/{worker_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_worker(worker_id: int, db: Session = Depends(get_db)):
    worker = db.get(Worker, worker_id)
    if not worker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Worker {worker_id} not found.")
    db.delete(worker)
    db.commit()
