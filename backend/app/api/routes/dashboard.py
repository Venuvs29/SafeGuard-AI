from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Alert, Camera, Department, SafetyEvent, Worker, Zone
from app.schemas.safety import CameraStatsRead, DashboardStatsRead, DepartmentStatsItem
from app.services.safety_service import (
    CLOSED_EVENT_STATUSES,
    compute_score_from_events,
    get_rule_map,
    highest_status,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/stats", response_model=DashboardStatsRead)
def get_dashboard_stats(db: Session = Depends(get_db)):
    total_workers = db.scalar(select(func.count(Worker.id))) or 0
    total_departments = db.scalar(select(func.count(Department.id))) or 0
    total_zones = db.scalar(select(func.count(Zone.id))) or 0
    cams = db.scalars(select(Camera)).all()
    all_events = db.scalars(select(SafetyEvent)).all()
    open_events = [ev for ev in all_events if ev.status not in CLOSED_EVENT_STATUSES]
    resolved_incidents = sum(1 for ev in all_events if ev.status == "resolved")
    dismissed_incidents = sum(1 for ev in all_events if ev.status == "dismissed")
    unack_alerts = db.scalar(select(func.count(Alert.id)).where(Alert.acknowledged.is_(False))) or 0
    rule_map = get_rule_map(db)

    departments = db.scalars(select(Department)).all()
    if departments:
        dept_scores = []
        for dept in departments:
            d_events = [ev for ev in open_events if ev.department_id == dept.id]
            dept_scores.append(compute_score_from_events(d_events, rule_map))
        safety_score = round(sum(dept_scores) / len(dept_scores))
    else:
        safety_score = 100

    # Safe workers = workers with no open events linked to them
    workers_with_open_events = {ev.worker_id for ev in open_events if ev.worker_id is not None}
    safe_workers = max(0, total_workers - len(workers_with_open_events))

    return {
        "total_workers": total_workers,
        "total_departments": total_departments,
        "total_zones": total_zones,
        "total_cameras": len(cams),
        "online_cameras": sum(1 for c in cams if c.status == "online"),
        "offline_cameras": sum(1 for c in cams if c.status == "offline"),
        "maintenance_cameras": sum(1 for c in cams if c.status == "maintenance"),
        "safety_score": safety_score,
        "active_incidents": len(open_events),
        "resolved_incidents": resolved_incidents,
        "dismissed_incidents": dismissed_incidents,
        "unacknowledged_alerts": unack_alerts,
        "status_counts": {
            "safe": safe_workers,
            "warning": sum(1 for ev in open_events if ev.severity == "warning"),
            "critical": sum(1 for ev in open_events if ev.severity == "critical"),
            "emergency": sum(1 for ev in open_events if ev.severity == "emergency"),
        },
        "data_source": "sqlite_database",
    }


@router.get("/department-stats", response_model=list[DepartmentStatsItem])
def get_department_stats(db: Session = Depends(get_db)):
    departments = db.scalars(select(Department).order_by(Department.id.asc())).all()
    rule_map = get_rule_map(db)
    results = []
    for dept in departments:
        cams = db.scalars(select(Camera).where(Camera.department_id == dept.id)).all()
        zones = db.scalar(select(func.count(Zone.id)).where(Zone.department_id == dept.id)) or 0
        workers = db.scalar(select(func.count(Worker.id)).where(Worker.department_id == dept.id)) or 0
        all_events = db.scalars(select(SafetyEvent).where(SafetyEvent.department_id == dept.id)).all()
        open_events = [ev for ev in all_events if ev.status not in CLOSED_EVENT_STATUSES]
        resolved_events = sum(1 for ev in all_events if ev.status == "resolved")
        dismissed_events = sum(1 for ev in all_events if ev.status == "dismissed")
        results.append(
            {
                "department_id": dept.id,
                "department_code": dept.department_code,
                "department_name": dept.department_name,
                "worker_count": workers,
                "zone_count": zones,
                "camera_count": len(cams),
                "online_cameras": sum(1 for c in cams if c.status == "online"),
                "offline_cameras": sum(1 for c in cams if c.status == "offline"),
                "maintenance_cameras": sum(1 for c in cams if c.status == "maintenance"),
                "total_events": len(all_events),
                "open_events": len(open_events),
                "resolved_events": resolved_events,
                "dismissed_events": dismissed_events,
                "safety_score": compute_score_from_events(open_events, rule_map),
                "safety_status": highest_status(open_events),
            }
        )
    return results


@router.get("/camera-stats", response_model=CameraStatsRead)
def get_camera_stats(db: Session = Depends(get_db)):
    cams = db.scalars(select(Camera)).all()
    departments = db.scalars(select(Department).order_by(Department.id.asc())).all()
    by_department = []
    for dept in departments:
        dept_cams = [c for c in cams if c.department_id == dept.id]
        by_department.append(
            {
                "department_id": dept.id,
                "department_name": dept.department_name,
                "total": len(dept_cams),
                "online": sum(1 for c in dept_cams if c.status == "online"),
                "offline": sum(1 for c in dept_cams if c.status == "offline"),
                "maintenance": sum(1 for c in dept_cams if c.status == "maintenance"),
            }
        )
    return {
        "total_cameras": len(cams),
        "online_cameras": sum(1 for c in cams if c.status == "online"),
        "offline_cameras": sum(1 for c in cams if c.status == "offline"),
        "maintenance_cameras": sum(1 for c in cams if c.status == "maintenance"),
        "by_department": by_department,
    }
