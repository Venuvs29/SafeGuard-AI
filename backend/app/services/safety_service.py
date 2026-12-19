from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Camera, Department, PpeRequirement, SafetyEvent, SafetyRule, Task, Worker, Zone

SEVERITY_RANK = {"safe": 0, "warning": 1, "critical": 2, "emergency": 3}
CLOSED_EVENT_STATUSES = frozenset({"resolved", "dismissed"})


def get_department_or_404(db: Session, department_id: int) -> Department:
    dept = db.get(Department, department_id)
    if not dept:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department {department_id} not found.",
        )
    return dept


def get_zone_or_404(db: Session, zone_id: int) -> Zone:
    zone = db.get(Zone, zone_id)
    if not zone:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zone {zone_id} not found.",
        )
    return zone


def validate_zone_belongs_to_department(db: Session, department_id: int, zone_id: int) -> tuple[Department, Zone]:
    dept = get_department_or_404(db, department_id)
    zone = get_zone_or_404(db, zone_id)
    if zone.department_id != dept.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Zone '{zone.zone_name}' (id={zone.id}) belongs to department id={zone.department_id}, not id={dept.id}.",
        )
    return dept, zone


def validate_task_belongs_to_department(db: Session, department_id: int, task_id: int | None) -> Task | None:
    if task_id is None:
        return None
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found.",
        )
    if task.department_id != department_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Task '{task.task_name}' (id={task.id}) belongs to department id={task.department_id}, not id={department_id}.",
        )
    return task


def compute_score_from_events(open_events: list[SafetyEvent], rule_map: dict[str, SafetyRule]) -> int:
    deduction = 0
    for ev in open_events:
        if ev.status in CLOSED_EVENT_STATUSES:
            continue
        rule = rule_map.get(ev.violation_type)
        if rule and rule.enabled:
            deduction += rule.deduction_points
        else:
            fallback = {"warning": 5, "critical": 10, "emergency": 20}.get(ev.severity, 5)
            deduction += fallback
    return max(0, 100 - deduction)


def highest_status(events: list[SafetyEvent]) -> str:
    best = "safe"
    for ev in events:
        if ev.status in CLOSED_EVENT_STATUSES:
            continue
        if SEVERITY_RANK.get(ev.severity, 0) > SEVERITY_RANK[best]:
            best = ev.severity
    return best


def get_rule_map(db: Session) -> dict[str, SafetyRule]:
    rules = db.scalars(select(SafetyRule)).all()
    return {r.violation_type: r for r in rules}


def get_required_ppe_for_zone(db: Session, zone_id: int) -> list[str]:
    rows = db.scalars(
        select(PpeRequirement.ppe_type)
        .where(PpeRequirement.zone_id == zone_id, PpeRequirement.required.is_(True))
        .distinct()
    ).all()
    return list(rows)


def get_required_ppe_for_worker(db: Session, zone_id: int, task_id: int | None) -> list[str]:
    items = set(get_required_ppe_for_zone(db, zone_id))
    if task_id is not None:
        task_items = db.scalars(
            select(PpeRequirement.ppe_type)
            .where(PpeRequirement.task_id == task_id, PpeRequirement.required.is_(True))
        ).all()
        items.update(task_items)
    return sorted(items)


def serialize_department(db: Session, dept: Department, rule_map: dict[str, SafetyRule] | None = None) -> dict:
    if rule_map is None:
        rule_map = get_rule_map(db)
    zone_count = db.scalar(select(func.count(Zone.id)).where(Zone.department_id == dept.id)) or 0
    worker_count = db.scalar(select(func.count(Worker.id)).where(Worker.department_id == dept.id)) or 0
    cams = db.scalars(select(Camera).where(Camera.department_id == dept.id)).all()
    open_events = db.scalars(
        select(SafetyEvent).where(
            SafetyEvent.department_id == dept.id,
            SafetyEvent.status.notin_(CLOSED_EVENT_STATUSES),
        )
    ).all()
    return {
        "id": dept.id,
        "department_code": dept.department_code,
        "department_name": dept.department_name,
        "description": dept.description,
        "status": dept.status,
        "created_at": dept.created_at,
        "zone_count": zone_count,
        "camera_count": len(cams),
        "online_camera_count": sum(1 for c in cams if c.status == "online"),
        "offline_camera_count": sum(1 for c in cams if c.status == "offline"),
        "maintenance_camera_count": sum(1 for c in cams if c.status == "maintenance"),
        "worker_count": worker_count,
        "open_event_count": len(open_events),
        "safety_score": compute_score_from_events(open_events, rule_map),
        "safety_status": highest_status(open_events),
    }
