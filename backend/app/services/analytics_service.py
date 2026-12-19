"""Database-backed Reports & Analytics service (Step 5).

All metrics, KPIs, distributions, and trends are aggregated via SQLAlchemy
queries against persisted SQLite records.

Strict rules enforced:
- No hardcoded sample numbers or fabricated metrics.
- Detections, Incidents (safety_events), and Alerts are strictly separated.
- Dismissed incidents are NEVER counted in resolved totals.
- Average acknowledgement & resolution times use ONLY valid non-null timestamps
  where target_ts >= created_at.
- PPE compliance percentages are returned as None when no real persisted PPE
  compliance records exist.
- Unavailable activities are reported as unavailable, never as detected.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    ActivityDetection,
    Alert,
    Camera,
    Department,
    Detection,
    PpeComplianceRecord,
    SafetyEvent,
    SafetyZonePolygon,
    Zone,
)
from app.services.activity_service import activity_service
from app.services.ppe_service import ppe_service

VALID_RANGE_PRESETS = {"today", "7d", "30d", "90d", "custom"}
VALID_ZONE_TYPES = {"restricted", "danger", "warning"}
VALID_SEVERITIES = {"warning", "critical", "emergency"}
VALID_STATUSES = {"open", "acknowledged", "investigating", "resolved", "dismissed"}


@dataclass(frozen=True)
class DateRangeFilter:
    preset: str
    start_date: date
    end_date: date
    start_dt: datetime
    end_dt: datetime

    def to_dict(self) -> dict[str, str]:
        return {
            "preset": self.preset,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
        }


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_date(raw: str, label: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} '{raw}'. Expected YYYY-MM-DD format.",
        ) from exc


def resolve_date_range(
    range_preset: str = "30d",
    start_date: str | None = None,
    end_date: str | None = None,
) -> DateRangeFilter:
    preset = (range_preset or "30d").strip().lower()
    if start_date or end_date:
        preset = "custom"

    if preset not in VALID_RANGE_PRESETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid range '{range_preset}'. Allowed: today, 7d, 30d, 90d, custom.",
        )

    today = datetime.now(timezone.utc).date()

    if preset == "today":
        s_date, e_date = today, today
    elif preset == "7d":
        s_date, e_date = today - timedelta(days=6), today
    elif preset == "30d":
        s_date, e_date = today - timedelta(days=29), today
    elif preset == "90d":
        s_date, e_date = today - timedelta(days=89), today
    else:
        if not start_date or not end_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom date range requires both start_date and end_date (YYYY-MM-DD).",
            )
        s_date = _parse_iso_date(start_date, "start_date")
        e_date = _parse_iso_date(end_date, "end_date")
        if s_date > e_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="start_date cannot be after end_date.",
            )
        if (e_date - s_date).days > 366:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom date range cannot exceed 366 days.",
            )

    start_dt = datetime(s_date.year, s_date.month, s_date.day, 0, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(e_date.year, e_date.month, e_date.day, 23, 59, 59, 999999, tzinfo=timezone.utc)
    return DateRangeFilter(
        preset=preset,
        start_date=s_date,
        end_date=e_date,
        start_dt=start_dt,
        end_dt=end_dt,
    )


def validate_optional_filters(
    db: Session,
    *,
    department_id: int | None = None,
    camera_id: int | None = None,
    zone_type: str | None = None,
    severity: str | None = None,
    inc_status: str | None = None,
) -> None:
    if department_id is not None and not db.get(Department, department_id):
        raise HTTPException(status_code=404, detail=f"Department {department_id} not found.")
    if camera_id is not None:
        cam = db.get(Camera, camera_id)
        if not cam:
            raise HTTPException(status_code=404, detail=f"Camera {camera_id} not found.")
        if department_id is not None and cam.department_id != department_id:
            raise HTTPException(
                status_code=400,
                detail=f"Camera {camera_id} does not belong to department {department_id}.",
            )
    if zone_type is not None and zone_type not in VALID_ZONE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid zone_type '{zone_type}'. Allowed: restricted, danger, warning.",
        )
    if severity is not None and severity not in VALID_SEVERITIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid severity '{severity}'. Allowed: warning, critical, emergency.",
        )
    if inc_status is not None and inc_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status '{inc_status}'. Allowed: open, acknowledged, investigating, resolved, dismissed.",
        )


def _pct(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100.0, 1)


def _avg_seconds(pairs: list[tuple[datetime | None, datetime | None]]) -> float | None:
    deltas: list[float] = []
    for start_ts, end_ts in pairs:
        if start_ts is None or end_ts is None:
            continue
        diff = (_ensure_utc(end_ts) - _ensure_utc(start_ts)).total_seconds()
        if diff >= 0:
            deltas.append(diff)
    if not deltas:
        return None
    return round(sum(deltas) / len(deltas), 1)


def _event_filters(
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
    severity: str | None = None,
    inc_status: str | None = None,
) -> list[Any]:
    conds: list[Any] = [
        SafetyEvent.created_at >= dr.start_dt,
        SafetyEvent.created_at <= dr.end_dt,
    ]
    if department_id is not None:
        conds.append(SafetyEvent.department_id == department_id)
    if camera_id is not None:
        conds.append(SafetyEvent.camera_id == camera_id)
    if severity is not None:
        conds.append(SafetyEvent.severity == severity)
    if inc_status is not None:
        conds.append(SafetyEvent.status == inc_status)
    return conds


def _activity_filters(
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
    severity: str | None = None,
) -> list[Any]:
    conds: list[Any] = [
        ActivityDetection.detected_at >= dr.start_dt,
        ActivityDetection.detected_at <= dr.end_dt,
    ]
    if department_id is not None:
        conds.append(ActivityDetection.department_id == department_id)
    if camera_id is not None:
        conds.append(ActivityDetection.camera_id == camera_id)
    if severity is not None:
        conds.append(ActivityDetection.severity == severity)
    return conds


def _iter_dates(start_d: date, end_d: date) -> list[str]:
    days: list[str] = []
    cur = start_d
    while cur <= end_d:
        days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _ppe_status_snapshot(db: Session, dr: DateRangeFilter, department_id: int | None, camera_id: int | None) -> dict[str, Any]:
    info = ppe_service.get_model_info(load_if_needed=False)
    model_status = str(info.get("status", "pending"))

    stmt = select(
        func.count(PpeComplianceRecord.id).label("total"),
        func.sum(case((PpeComplianceRecord.overall_status == "compliant", 1), else_=0)).label("overall_compliant"),
        func.sum(case((PpeComplianceRecord.overall_status == "non_compliant", 1), else_=0)).label("overall_non_compliant"),
        func.sum(case((PpeComplianceRecord.overall_status == "uncertain", 1), else_=0)).label("overall_uncertain"),
        func.sum(case((PpeComplianceRecord.helmet_status == "detected", 1), else_=0)).label("helmet_detected"),
        func.sum(case((PpeComplianceRecord.helmet_status == "not_detected", 1), else_=0)).label("helmet_missing"),
        func.sum(case((PpeComplianceRecord.safety_vest_status == "detected", 1), else_=0)).label("vest_detected"),
        func.sum(case((PpeComplianceRecord.safety_vest_status == "not_detected", 1), else_=0)).label("vest_missing"),
    ).select_from(PpeComplianceRecord)

    if department_id is not None or camera_id is not None:
        stmt = stmt.join(Camera, PpeComplianceRecord.camera_id == Camera.id)
        if department_id is not None:
            stmt = stmt.where(Camera.department_id == department_id)
        if camera_id is not None:
            stmt = stmt.where(PpeComplianceRecord.camera_id == camera_id)

    stmt = stmt.where(
        PpeComplianceRecord.evaluated_at >= dr.start_dt,
        PpeComplianceRecord.evaluated_at <= dr.end_dt,
        PpeComplianceRecord.overall_status != "unavailable",
    )
    row = db.execute(stmt).one()
    total = int(row.total or 0)
    h_det = int(row.helmet_detected or 0)
    h_miss = int(row.helmet_missing or 0)
    v_det = int(row.vest_detected or 0)
    v_miss = int(row.vest_missing or 0)
    o_comp = int(row.overall_compliant or 0)
    o_non = int(row.overall_non_compliant or 0)
    o_unc = int(row.overall_uncertain or 0)

    has_data = total > 0
    return {
        "model_status": model_status,
        "model_loaded": bool(info.get("loaded", False)),
        "model_path": info.get("model_path"),
        "supported_ppe_classes": info.get("supported_ppe_classes", []),
        "has_data": has_data,
        "total_evaluations": total,
        "compliant_count": o_comp,
        "non_compliant_count": o_non,
        "uncertain_count": o_unc,
        "helmet_detected": h_det,
        "helmet_missing": h_miss,
        "safety_vest_detected": v_det,
        "safety_vest_missing": v_miss,
        "helmet_compliance_pct": _pct(h_det, h_det + h_miss) if has_data else None,
        "safety_vest_compliance_pct": _pct(v_det, v_det + v_miss) if has_data else None,
        "overall_compliance_pct": _pct(o_comp, o_comp + o_non) if has_data else None,
        "message": (
            None
            if has_data
            else (
                info.get("error")
                or f"PPE model status is '{model_status}'. No persisted PPE compliance records exist for the selected range."
            )
        ),
    }


def get_overview(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
) -> dict[str, Any]:
    ev_conds = _event_filters(dr, department_id=department_id, camera_id=camera_id)

    # Single aggregate query for incidents (SafetyEvent) — each row counted once
    inc_row = db.execute(
        select(
            func.count(SafetyEvent.id).label("total"),
            func.sum(case((SafetyEvent.status == "open", 1), else_=0)).label("open_count"),
            func.sum(case((SafetyEvent.status == "acknowledged", 1), else_=0)).label("ack_count"),
            func.sum(case((SafetyEvent.status == "investigating", 1), else_=0)).label("inv_count"),
            func.sum(case((SafetyEvent.status == "resolved", 1), else_=0)).label("resolved_count"),
            func.sum(case((SafetyEvent.status == "dismissed", 1), else_=0)).label("dismissed_count"),
            func.sum(
                case(
                    (
                        SafetyEvent.severity.in_(["critical", "emergency"])
                        & SafetyEvent.status.notin_(["resolved", "dismissed"]),
                        1,
                    ),
                    else_=0,
                )
            ).label("active_critical"),
            func.sum(case((SafetyEvent.severity == "warning", 1), else_=0)).label("sev_warning"),
            func.sum(case((SafetyEvent.severity == "critical", 1), else_=0)).label("sev_critical"),
            func.sum(case((SafetyEvent.severity == "emergency", 1), else_=0)).label("sev_emergency"),
            func.sum(case((SafetyEvent.violation_type == "restricted_zone_entry", 1), else_=0)).label("restricted_entries"),
            func.sum(case((SafetyEvent.violation_type == "danger_zone_entry", 1), else_=0)).label("danger_entries"),
            func.sum(case((SafetyEvent.violation_type == "warning_zone_entry", 1), else_=0)).label("warning_entries"),
            func.sum(case((SafetyEvent.violation_type.like("%_zone_exit"), 1), else_=0)).label("zone_exits"),
        )
        .select_from(SafetyEvent)
        .where(*ev_conds)
    ).one()

    restricted_entries = int(inc_row.restricted_entries or 0)
    danger_entries = int(inc_row.danger_entries or 0)
    warning_entries = int(inc_row.warning_entries or 0)
    total_zone_violations = restricted_entries + danger_entries + warning_entries

    # Alerts strictly from alerts table (joined to SafetyEvent only for dept/cam filter)
    alert_stmt = (
        select(
            func.count(Alert.id).label("total"),
            func.sum(case((Alert.is_read.is_(False), 1), else_=0)).label("unread"),
            func.sum(case((Alert.acknowledged.is_(False), 1), else_=0)).label("unack"),
        )
        .select_from(Alert)
        .join(SafetyEvent, Alert.event_id == SafetyEvent.id)
        .where(Alert.created_at >= dr.start_dt, Alert.created_at <= dr.end_dt)
    )
    if department_id is not None:
        alert_stmt = alert_stmt.where(SafetyEvent.department_id == department_id)
    if camera_id is not None:
        alert_stmt = alert_stmt.where(SafetyEvent.camera_id == camera_id)
    alert_row = db.execute(alert_stmt).one()

    # Raw AI Detections strictly from detections table
    det_stmt = select(func.count(Detection.id)).select_from(Detection).join(Camera, Detection.camera_id == Camera.id).where(
        Detection.detected_at >= dr.start_dt,
        Detection.detected_at <= dr.end_dt,
    )
    if department_id is not None:
        det_stmt = det_stmt.where(Camera.department_id == department_id)
    if camera_id is not None:
        det_stmt = det_stmt.where(Detection.camera_id == camera_id)
    total_ai_detections = int(db.scalar(det_stmt) or 0)

    # Unsafe activity detections strictly from activity_detections table
    act_conds = _activity_filters(dr, department_id=department_id, camera_id=camera_id)
    act_row = db.execute(
        select(
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.activity_type == "mobile_phone_usage", 1), else_=0)).label("phone_total"),
            func.sum(
                case(
                    (
                        (ActivityDetection.activity_type == "mobile_phone_usage")
                        & (ActivityDetection.verification_status == "detected"),
                        1,
                    ),
                    else_=0,
                )
            ).label("phone_confirmed"),
            func.sum(case((ActivityDetection.activity_type == "running", 1), else_=0)).label("running_total"),
            func.sum(
                case(
                    (
                        (ActivityDetection.activity_type == "running")
                        & (ActivityDetection.verification_status == "detected"),
                        1,
                    ),
                    else_=0,
                )
            ).label("running_confirmed"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed_total"),
            func.sum(case((ActivityDetection.verification_status == "suspected", 1), else_=0)).label("suspected_total"),
        )
        .select_from(ActivityDetection)
        .where(*act_conds)
    ).one()

    # Camera counts
    cam_conds: list[Any] = []
    if department_id is not None:
        cam_conds.append(Camera.department_id == department_id)
    if camera_id is not None:
        cam_conds.append(Camera.id == camera_id)
    cam_row = db.execute(
        select(
            func.count(Camera.id).label("total"),
            func.sum(case((Camera.status == "online", 1), else_=0)).label("online"),
            func.sum(case((Camera.status == "offline", 1), else_=0)).label("offline"),
            func.sum(case((Camera.status == "maintenance", 1), else_=0)).label("maintenance"),
        )
        .select_from(Camera)
        .where(*cam_conds)
    ).one()

    dept_count = int(
        db.scalar(
            select(func.count(Department.id)).where(
                *([] if department_id is None else [Department.id == department_id])
            )
        )
        or 0
    )

    ppe_snapshot = _ppe_status_snapshot(db, dr, department_id, camera_id)

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id, "camera_id": camera_id},
        "data_source": "sqlite_database",
        "incidents": {
            "total": int(inc_row.total or 0),
            "open": int(inc_row.open_count or 0),
            "acknowledged": int(inc_row.ack_count or 0),
            "investigating": int(inc_row.inv_count or 0),
            "resolved": int(inc_row.resolved_count or 0),
            "dismissed": int(inc_row.dismissed_count or 0),
            "critical_active": int(inc_row.active_critical or 0),
            "by_severity": {
                "warning": int(inc_row.sev_warning or 0),
                "critical": int(inc_row.sev_critical or 0),
                "emergency": int(inc_row.sev_emergency or 0),
            },
        },
        "alerts": {
            "total": int(alert_row.total or 0),
            "unread": int(alert_row.unread or 0),
            "unacknowledged": int(alert_row.unack or 0),
        },
        "detections": {
            "total_ai_detections": total_ai_detections,
            "total_activity_detections": int(act_row.total or 0),
            "confirmed_activity_detections": int(act_row.confirmed_total or 0),
            "suspected_activity_detections": int(act_row.suspected_total or 0),
        },
        "safety_zones": {
            "total_violations": total_zone_violations,
            "restricted_entries": restricted_entries,
            "danger_entries": danger_entries,
            "warning_entries": warning_entries,
            "exits": int(inc_row.zone_exits or 0),
        },
        "activities": {
            "mobile_phone_usage_total": int(act_row.phone_total or 0),
            "mobile_phone_usage_confirmed": int(act_row.phone_confirmed or 0),
            "running_total": int(act_row.running_total or 0),
            "running_confirmed": int(act_row.running_confirmed or 0),
        },
        "ppe": ppe_snapshot,
        "cameras": {
            "total": int(cam_row.total or 0),
            "active_online": int(cam_row.online or 0),
            "offline": int(cam_row.offline or 0),
            "maintenance": int(cam_row.maintenance or 0),
        },
        "departments_count": dept_count,
    }


def get_trends(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
) -> dict[str, Any]:
    ev_conds = _event_filters(dr, department_id=department_id, camera_id=camera_id)
    ev_day = func.date(SafetyEvent.created_at)
    ev_rows = db.execute(
        select(
            ev_day.label("day"),
            func.count(SafetyEvent.id).label("incidents"),
            func.sum(case((SafetyEvent.severity == "warning", 1), else_=0)).label("warning"),
            func.sum(case((SafetyEvent.severity == "critical", 1), else_=0)).label("critical"),
            func.sum(case((SafetyEvent.severity == "emergency", 1), else_=0)).label("emergency"),
            func.sum(case((SafetyEvent.violation_type.like("%_zone_entry"), 1), else_=0)).label("zone_entries"),
        )
        .where(*ev_conds)
        .group_by(ev_day)
    ).all()
    ev_map = {str(r.day): r for r in ev_rows}

    act_conds = _activity_filters(dr, department_id=department_id, camera_id=camera_id)
    act_day = func.date(ActivityDetection.detected_at)
    act_rows = db.execute(
        select(
            act_day.label("day"),
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.activity_type == "mobile_phone_usage", 1), else_=0)).label("phone"),
            func.sum(case((ActivityDetection.activity_type == "running", 1), else_=0)).label("running"),
        )
        .where(*act_conds)
        .group_by(act_day)
    ).all()
    act_map = {str(r.day): r for r in act_rows}

    al_day = func.date(Alert.created_at)
    al_stmt = (
        select(al_day.label("day"), func.count(Alert.id).label("total"))
        .select_from(Alert)
        .join(SafetyEvent, Alert.event_id == SafetyEvent.id)
        .where(Alert.created_at >= dr.start_dt, Alert.created_at <= dr.end_dt)
    )
    if department_id is not None:
        al_stmt = al_stmt.where(SafetyEvent.department_id == department_id)
    if camera_id is not None:
        al_stmt = al_stmt.where(SafetyEvent.camera_id == camera_id)
    al_map = {str(r.day): int(r.total or 0) for r in db.execute(al_stmt.group_by(al_day)).all()}

    series = []
    for day_str in _iter_dates(dr.start_date, dr.end_date):
        er = ev_map.get(day_str)
        ar = act_map.get(day_str)
        series.append(
            {
                "date": day_str,
                "incidents": int(er.incidents or 0) if er else 0,
                "warning": int(er.warning or 0) if er else 0,
                "critical": int(er.critical or 0) if er else 0,
                "emergency": int(er.emergency or 0) if er else 0,
                "zone_entries": int(er.zone_entries or 0) if er else 0,
                "activity_detections": int(ar.total or 0) if ar else 0,
                "mobile_phone_usage": int(ar.phone or 0) if ar else 0,
                "running": int(ar.running or 0) if ar else 0,
                "alerts": al_map.get(day_str, 0),
            }
        )

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id, "camera_id": camera_id},
        "series": series,
    }


def get_department_analytics(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
) -> dict[str, Any]:
    dept_stmt = select(Department).order_by(Department.id.asc())
    if department_id is not None:
        dept_stmt = dept_stmt.where(Department.id == department_id)
    depts = db.scalars(dept_stmt).all()

    ev_rows = db.execute(
        select(
            SafetyEvent.department_id,
            func.count(SafetyEvent.id).label("total"),
            func.sum(case((SafetyEvent.status == "open", 1), else_=0)).label("open_count"),
            func.sum(case((SafetyEvent.status == "resolved", 1), else_=0)).label("resolved_count"),
            func.sum(case((SafetyEvent.status == "dismissed", 1), else_=0)).label("dismissed_count"),
            func.sum(case((SafetyEvent.severity.in_(["critical", "emergency"]), 1), else_=0)).label("critical_total"),
            func.sum(case((SafetyEvent.violation_type.like("%_zone_entry"), 1), else_=0)).label("zone_violations"),
        )
        .where(*_event_filters(dr, department_id=department_id))
        .group_by(SafetyEvent.department_id)
    ).all()
    ev_by_dept = {r.department_id: r for r in ev_rows}

    act_rows = db.execute(
        select(
            ActivityDetection.department_id,
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed"),
        )
        .where(*_activity_filters(dr, department_id=department_id))
        .group_by(ActivityDetection.department_id)
    ).all()
    act_by_dept = {r.department_id: r for r in act_rows}

    ppe_rows = db.execute(
        select(
            Camera.department_id,
            func.count(PpeComplianceRecord.id).label("total"),
            func.sum(case((PpeComplianceRecord.overall_status == "compliant", 1), else_=0)).label("compliant"),
            func.sum(case((PpeComplianceRecord.overall_status == "non_compliant", 1), else_=0)).label("non_compliant"),
        )
        .select_from(PpeComplianceRecord)
        .join(Camera, PpeComplianceRecord.camera_id == Camera.id)
        .where(
            PpeComplianceRecord.evaluated_at >= dr.start_dt,
            PpeComplianceRecord.evaluated_at <= dr.end_dt,
            PpeComplianceRecord.overall_status != "unavailable",
            *([] if department_id is None else [Camera.department_id == department_id]),
        )
        .group_by(Camera.department_id)
    ).all()
    ppe_by_dept = {r.department_id: r for r in ppe_rows}

    cam_rows = db.execute(
        select(
            Camera.department_id,
            func.count(Camera.id).label("total"),
            func.sum(case((Camera.status == "online", 1), else_=0)).label("online"),
        )
        .where(*([] if department_id is None else [Camera.department_id == department_id]))
        .group_by(Camera.department_id)
    ).all()
    cam_by_dept = {r.department_id: r for r in cam_rows}

    items = []
    for d in depts:
        er = ev_by_dept.get(d.id)
        ar = act_by_dept.get(d.id)
        pr = ppe_by_dept.get(d.id)
        cr = cam_by_dept.get(d.id)
        p_comp = int(pr.compliant or 0) if pr else 0
        p_non = int(pr.non_compliant or 0) if pr else 0
        p_total = int(pr.total or 0) if pr else 0
        items.append(
            {
                "department_id": d.id,
                "department_code": d.department_code,
                "department_name": d.department_name,
                "camera_count": int(cr.total or 0) if cr else 0,
                "online_cameras": int(cr.online or 0) if cr else 0,
                "total_incidents": int(er.total or 0) if er else 0,
                "open_incidents": int(er.open_count or 0) if er else 0,
                "resolved_incidents": int(er.resolved_count or 0) if er else 0,
                "dismissed_incidents": int(er.dismissed_count or 0) if er else 0,
                "critical_incidents": int(er.critical_total or 0) if er else 0,
                "safety_zone_violations": int(er.zone_violations or 0) if er else 0,
                "unsafe_activity_detections": int(ar.total or 0) if ar else 0,
                "confirmed_activity_detections": int(ar.confirmed or 0) if ar else 0,
                "ppe_evaluations": p_total,
                "ppe_compliance_pct": _pct(p_comp, p_comp + p_non) if p_total > 0 else None,
            }
        )

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id},
        "items": items,
    }


def get_safety_zone_analytics(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
    zone_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    sz_stmt = (
        select(SafetyZonePolygon, Department.department_name, Camera.camera_code, Camera.camera_name)
        .join(Department, SafetyZonePolygon.department_id == Department.id)
        .join(Camera, SafetyZonePolygon.camera_id == Camera.id)
    )
    if department_id is not None:
        sz_stmt = sz_stmt.where(SafetyZonePolygon.department_id == department_id)
    if camera_id is not None:
        sz_stmt = sz_stmt.where(SafetyZonePolygon.camera_id == camera_id)
    if zone_type is not None:
        sz_stmt = sz_stmt.where(SafetyZonePolygon.zone_type == zone_type)
    sz_rows = db.execute(sz_stmt.order_by(SafetyZonePolygon.id.asc())).all()
    sz_ids = [r[0].id for r in sz_rows]

    agg_map: dict[int, Any] = {}
    if sz_ids:
        agg_rows = db.execute(
            select(
                SafetyEvent.safety_zone_id,
                func.sum(case((SafetyEvent.violation_type.like("%_zone_entry"), 1), else_=0)).label("entries"),
                func.sum(case((SafetyEvent.violation_type.like("%_zone_exit"), 1), else_=0)).label("exits"),
                func.sum(case((SafetyEvent.severity == "warning", 1), else_=0)).label("sev_warning"),
                func.sum(case((SafetyEvent.severity == "critical", 1), else_=0)).label("sev_critical"),
                func.sum(case((SafetyEvent.severity == "emergency", 1), else_=0)).label("sev_emergency"),
            )
            .where(
                SafetyEvent.safety_zone_id.in_(sz_ids),
                SafetyEvent.created_at >= dr.start_dt,
                SafetyEvent.created_at <= dr.end_dt,
            )
            .group_by(SafetyEvent.safety_zone_id)
        ).all()
        agg_map = {r.safety_zone_id: r for r in agg_rows}

    zones_out = []
    for sz, dept_name, cam_code, cam_name in sz_rows:
        ar = agg_map.get(sz.id)
        entries = int(ar.entries or 0) if ar else 0
        exits = int(ar.exits or 0) if ar else 0
        zones_out.append(
            {
                "safety_zone_id": sz.id,
                "zone_name": sz.name,
                "zone_type": sz.zone_type,
                "severity": sz.severity,
                "active": sz.active,
                "department_id": sz.department_id,
                "department_name": dept_name,
                "camera_id": sz.camera_id,
                "camera_code": cam_code,
                "camera_name": cam_name,
                "entry_events": entries,
                "exit_events": exits,
                "total_violations": entries,
                "severity_distribution": {
                    "warning": int(ar.sev_warning or 0) if ar else 0,
                    "critical": int(ar.sev_critical or 0) if ar else 0,
                    "emergency": int(ar.sev_emergency or 0) if ar else 0,
                },
            }
        )

    # Paginated zone incident history
    hist_conds: list[Any] = [
        SafetyEvent.safety_zone_id.is_not(None),
        SafetyEvent.created_at >= dr.start_dt,
        SafetyEvent.created_at <= dr.end_dt,
    ]
    if department_id is not None:
        hist_conds.append(SafetyEvent.department_id == department_id)
    if camera_id is not None:
        hist_conds.append(SafetyEvent.camera_id == camera_id)
    if zone_type is not None:
        hist_conds.append(SafetyEvent.safety_zone_id.in_(sz_ids) if sz_ids else False)

    hist_total = int(db.scalar(select(func.count(SafetyEvent.id)).where(*hist_conds)) or 0)
    hist_rows = db.execute(
        select(SafetyEvent, SafetyZonePolygon.name, SafetyZonePolygon.zone_type, Department.department_name, Camera.camera_code)
        .outerjoin(SafetyZonePolygon, SafetyEvent.safety_zone_id == SafetyZonePolygon.id)
        .join(Department, SafetyEvent.department_id == Department.id)
        .outerjoin(Camera, SafetyEvent.camera_id == Camera.id)
        .where(*hist_conds)
        .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    history_items = [
        {
            "id": ev.id,
            "code": f"INC-{ev.id:04d}",
            "safety_zone_id": ev.safety_zone_id,
            "zone_name": sz_name or "",
            "zone_type": sz_type or "",
            "department_name": dept_name,
            "camera_code": cam_code or "",
            "track_id": ev.track_id,
            "violation_type": ev.violation_type,
            "severity": ev.severity,
            "status": ev.status,
            "created_at": _ensure_utc(ev.created_at).isoformat(),
        }
        for ev, sz_name, sz_type, dept_name, cam_code in hist_rows
    ]

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id, "camera_id": camera_id, "zone_type": zone_type},
        "zones": zones_out,
        "summary": {
            "total_zones": len(zones_out),
            "total_entries": sum(z["entry_events"] for z in zones_out),
            "total_exits": sum(z["exit_events"] for z in zones_out),
            "total_violations": sum(z["total_violations"] for z in zones_out),
        },
        "incident_history": {
            "items": history_items,
            "total": hist_total,
            "page": page,
            "page_size": page_size,
        },
    }


def get_activity_analytics(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
) -> dict[str, Any]:
    caps = activity_service.get_capabilities(True)
    supported_meta = caps.get("supported_activities", [])
    unavailable_meta = caps.get("unavailable_activities", [])
    supported_types = [s["activity_type"] for s in supported_meta]

    conds = _activity_filters(dr, department_id=department_id, camera_id=camera_id)
    if supported_types:
        conds.append(ActivityDetection.activity_type.in_(supported_types))

    type_rows = db.execute(
        select(
            ActivityDetection.activity_type,
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed"),
            func.sum(case((ActivityDetection.verification_status == "suspected", 1), else_=0)).label("suspected"),
            func.sum(case((ActivityDetection.severity == "warning", 1), else_=0)).label("sev_warning"),
            func.sum(case((ActivityDetection.severity == "critical", 1), else_=0)).label("sev_critical"),
            func.sum(case((ActivityDetection.severity == "emergency", 1), else_=0)).label("sev_emergency"),
        )
        .where(*conds)
        .group_by(ActivityDetection.activity_type)
    ).all()
    by_type_map = {r.activity_type: r for r in type_rows}

    activities_out = []
    for meta in supported_meta:
        atype = meta["activity_type"]
        r = by_type_map.get(atype)
        activities_out.append(
            {
                "activity_type": atype,
                "display_name": meta["display_name"],
                "support_status": meta["status"],
                "total_detections": int(r.total or 0) if r else 0,
                "confirmed_detections": int(r.confirmed or 0) if r else 0,
                "suspected_detections": int(r.suspected or 0) if r else 0,
                "severity_distribution": {
                    "warning": int(r.sev_warning or 0) if r else 0,
                    "critical": int(r.sev_critical or 0) if r else 0,
                    "emergency": int(r.sev_emergency or 0) if r else 0,
                },
            }
        )

    dept_rows = db.execute(
        select(
            Department.id,
            Department.department_name,
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed"),
            func.sum(case((ActivityDetection.verification_status == "suspected", 1), else_=0)).label("suspected"),
        )
        .select_from(ActivityDetection)
        .join(Department, ActivityDetection.department_id == Department.id)
        .where(*conds)
        .group_by(Department.id, Department.department_name)
        .order_by(func.count(ActivityDetection.id).desc())
    ).all()

    cam_rows = db.execute(
        select(
            Camera.id,
            Camera.camera_code,
            Camera.camera_name,
            func.count(ActivityDetection.id).label("total"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed"),
        )
        .select_from(ActivityDetection)
        .join(Camera, ActivityDetection.camera_id == Camera.id)
        .where(*conds)
        .group_by(Camera.id, Camera.camera_code, Camera.camera_name)
        .order_by(func.count(ActivityDetection.id).desc())
    ).all()

    day_expr = func.date(ActivityDetection.detected_at)
    trend_rows = db.execute(
        select(
            day_expr.label("day"),
            func.sum(case((ActivityDetection.activity_type == "mobile_phone_usage", 1), else_=0)).label("mobile_phone_usage"),
            func.sum(case((ActivityDetection.activity_type == "running", 1), else_=0)).label("running"),
            func.sum(case((ActivityDetection.verification_status == "detected", 1), else_=0)).label("confirmed"),
            func.sum(case((ActivityDetection.verification_status == "suspected", 1), else_=0)).label("suspected"),
        )
        .where(*conds)
        .group_by(day_expr)
    ).all()
    trend_map = {str(r.day): r for r in trend_rows}

    trends = [
        {
            "date": d,
            "mobile_phone_usage": int(trend_map[d].mobile_phone_usage or 0) if d in trend_map else 0,
            "running": int(trend_map[d].running or 0) if d in trend_map else 0,
            "confirmed": int(trend_map[d].confirmed or 0) if d in trend_map else 0,
            "suspected": int(trend_map[d].suspected or 0) if d in trend_map else 0,
        }
        for d in _iter_dates(dr.start_date, dr.end_date)
    ]

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id, "camera_id": camera_id},
        "supported_activities": activities_out,
        "unavailable_activities": unavailable_meta,
        "by_department": [
            {
                "department_id": r.id,
                "department_name": r.department_name,
                "total": int(r.total or 0),
                "confirmed": int(r.confirmed or 0),
                "suspected": int(r.suspected or 0),
            }
            for r in dept_rows
        ],
        "by_camera": [
            {
                "camera_id": r.id,
                "camera_code": r.camera_code,
                "camera_name": r.camera_name,
                "total": int(r.total or 0),
                "confirmed": int(r.confirmed or 0),
            }
            for r in cam_rows
        ],
        "trends": trends,
    }


def get_ppe_analytics(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
) -> dict[str, Any]:
    snap = _ppe_status_snapshot(db, dr, department_id, camera_id)
    if not snap["has_data"]:
        return {
            "date_range": dr.to_dict(),
            "filters": {"department_id": department_id, "camera_id": camera_id},
            **snap,
            "by_department": [],
            "by_camera": [],
            "trends": [],
        }

    base_conds: list[Any] = [
        PpeComplianceRecord.evaluated_at >= dr.start_dt,
        PpeComplianceRecord.evaluated_at <= dr.end_dt,
        PpeComplianceRecord.overall_status != "unavailable",
    ]
    if department_id is not None:
        base_conds.append(Camera.department_id == department_id)
    if camera_id is not None:
        base_conds.append(PpeComplianceRecord.camera_id == camera_id)

    dept_rows = db.execute(
        select(
            Department.id,
            Department.department_name,
            func.count(PpeComplianceRecord.id).label("total"),
            func.sum(case((PpeComplianceRecord.overall_status == "compliant", 1), else_=0)).label("compliant"),
            func.sum(case((PpeComplianceRecord.overall_status == "non_compliant", 1), else_=0)).label("non_compliant"),
            func.sum(case((PpeComplianceRecord.helmet_status == "detected", 1), else_=0)).label("helmet_ok"),
            func.sum(case((PpeComplianceRecord.helmet_status == "not_detected", 1), else_=0)).label("helmet_miss"),
            func.sum(case((PpeComplianceRecord.safety_vest_status == "detected", 1), else_=0)).label("vest_ok"),
            func.sum(case((PpeComplianceRecord.safety_vest_status == "not_detected", 1), else_=0)).label("vest_miss"),
        )
        .select_from(PpeComplianceRecord)
        .join(Camera, PpeComplianceRecord.camera_id == Camera.id)
        .join(Department, Camera.department_id == Department.id)
        .where(*base_conds)
        .group_by(Department.id, Department.department_name)
    ).all()

    cam_rows = db.execute(
        select(
            Camera.id,
            Camera.camera_code,
            Camera.camera_name,
            func.count(PpeComplianceRecord.id).label("total"),
            func.sum(case((PpeComplianceRecord.overall_status == "non_compliant", 1), else_=0)).label("violations"),
            func.sum(case((PpeComplianceRecord.helmet_status == "not_detected", 1), else_=0)).label("helmet_missing"),
            func.sum(case((PpeComplianceRecord.safety_vest_status == "not_detected", 1), else_=0)).label("vest_missing"),
        )
        .select_from(PpeComplianceRecord)
        .join(Camera, PpeComplianceRecord.camera_id == Camera.id)
        .where(*base_conds)
        .group_by(Camera.id, Camera.camera_code, Camera.camera_name)
    ).all()

    day_expr = func.date(PpeComplianceRecord.evaluated_at)
    trend_rows = db.execute(
        select(
            day_expr.label("day"),
            func.sum(case((PpeComplianceRecord.overall_status == "compliant", 1), else_=0)).label("compliant"),
            func.sum(case((PpeComplianceRecord.overall_status == "non_compliant", 1), else_=0)).label("non_compliant"),
            func.sum(case((PpeComplianceRecord.helmet_status == "not_detected", 1), else_=0)).label("helmet_missing"),
            func.sum(case((PpeComplianceRecord.safety_vest_status == "not_detected", 1), else_=0)).label("vest_missing"),
        )
        .select_from(PpeComplianceRecord)
        .join(Camera, PpeComplianceRecord.camera_id == Camera.id)
        .where(*base_conds)
        .group_by(day_expr)
    ).all()
    tmap = {str(r.day): r for r in trend_rows}

    return {
        "date_range": dr.to_dict(),
        "filters": {"department_id": department_id, "camera_id": camera_id},
        **snap,
        "by_department": [
            {
                "department_id": r.id,
                "department_name": r.department_name,
                "total_evaluations": int(r.total or 0),
                "compliant": int(r.compliant or 0),
                "non_compliant": int(r.non_compliant or 0),
                "overall_compliance_pct": _pct(int(r.compliant or 0), int(r.compliant or 0) + int(r.non_compliant or 0)),
                "helmet_compliance_pct": _pct(int(r.helmet_ok or 0), int(r.helmet_ok or 0) + int(r.helmet_miss or 0)),
                "safety_vest_compliance_pct": _pct(int(r.vest_ok or 0), int(r.vest_ok or 0) + int(r.vest_miss or 0)),
            }
            for r in dept_rows
        ],
        "by_camera": [
            {
                "camera_id": r.id,
                "camera_code": r.camera_code,
                "camera_name": r.camera_name,
                "total_evaluations": int(r.total or 0),
                "violations": int(r.violations or 0),
                "helmet_missing": int(r.helmet_missing or 0),
                "safety_vest_missing": int(r.vest_missing or 0),
            }
            for r in cam_rows
        ],
        "trends": [
            {
                "date": d,
                "compliant": int(tmap[d].compliant or 0) if d in tmap else 0,
                "non_compliant": int(tmap[d].non_compliant or 0) if d in tmap else 0,
                "helmet_missing": int(tmap[d].helmet_missing or 0) if d in tmap else 0,
                "safety_vest_missing": int(tmap[d].vest_missing or 0) if d in tmap else 0,
            }
            for d in _iter_dates(dr.start_date, dr.end_date)
        ],
    }


def get_incident_analytics(
    db: Session,
    dr: DateRangeFilter,
    department_id: int | None = None,
    camera_id: int | None = None,
    severity: str | None = None,
    inc_status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    conds = _event_filters(
        dr,
        department_id=department_id,
        camera_id=camera_id,
        severity=severity,
        inc_status=inc_status,
    )

    cat_rows = db.execute(
        select(func.coalesce(SafetyEvent.category, "general").label("cat"), func.count(SafetyEvent.id).label("cnt"))
        .where(*conds)
        .group_by("cat")
        .order_by(func.count(SafetyEvent.id).desc())
    ).all()

    sev_rows = db.execute(
        select(SafetyEvent.severity, func.count(SafetyEvent.id).label("cnt"))
        .where(*conds)
        .group_by(SafetyEvent.severity)
    ).all()
    sev_map = {"warning": 0, "critical": 0, "emergency": 0}
    for r in sev_rows:
        sev_map[r.severity] = int(r.cnt or 0)

    stat_rows = db.execute(
        select(SafetyEvent.status, func.count(SafetyEvent.id).label("cnt"))
        .where(*conds)
        .group_by(SafetyEvent.status)
    ).all()
    stat_map = {"open": 0, "acknowledged": 0, "investigating": 0, "resolved": 0, "dismissed": 0}
    for r in stat_rows:
        stat_map[r.status] = int(r.cnt or 0)

    dept_rows = db.execute(
        select(Department.id, Department.department_name, func.count(SafetyEvent.id).label("cnt"))
        .select_from(SafetyEvent)
        .join(Department, SafetyEvent.department_id == Department.id)
        .where(*conds)
        .group_by(Department.id, Department.department_name)
        .order_by(func.count(SafetyEvent.id).desc())
    ).all()

    cam_rows = db.execute(
        select(Camera.id, Camera.camera_code, Camera.camera_name, func.count(SafetyEvent.id).label("cnt"))
        .select_from(SafetyEvent)
        .join(Camera, SafetyEvent.camera_id == Camera.id)
        .where(*conds)
        .group_by(Camera.id, Camera.camera_code, Camera.camera_name)
        .order_by(func.count(SafetyEvent.id).desc())
    ).all()

    # Narrow column projections for valid acknowledgement & resolution durations
    ack_pairs = db.execute(
        select(SafetyEvent.created_at, SafetyEvent.acknowledged_at).where(
            *conds, SafetyEvent.acknowledged_at.is_not(None)
        )
    ).all()
    res_pairs = db.execute(
        select(SafetyEvent.created_at, SafetyEvent.resolved_at).where(
            *conds,
            SafetyEvent.status == "resolved",  # Explicitly excludes 'dismissed'
            SafetyEvent.resolved_at.is_not(None),
        )
    ).all()

    total_rows = int(db.scalar(select(func.count(SafetyEvent.id)).where(*conds)) or 0)
    page_rows = db.execute(
        select(SafetyEvent, Department.department_name, Zone.zone_name, Camera.camera_code)
        .join(Department, SafetyEvent.department_id == Department.id)
        .join(Zone, SafetyEvent.zone_id == Zone.id)
        .outerjoin(Camera, SafetyEvent.camera_id == Camera.id)
        .where(*conds)
        .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = []
    for ev, dept_name, zone_name, cam_code in page_rows:
        ack_sec = None
        if ev.acknowledged_at is not None:
            d = (_ensure_utc(ev.acknowledged_at) - _ensure_utc(ev.created_at)).total_seconds()
            ack_sec = round(d, 1) if d >= 0 else None
        res_sec = None
        if ev.status == "resolved" and ev.resolved_at is not None:
            d = (_ensure_utc(ev.resolved_at) - _ensure_utc(ev.created_at)).total_seconds()
            res_sec = round(d, 1) if d >= 0 else None
        items.append(
            {
                "id": ev.id,
                "code": f"INC-{ev.id:04d}",
                "title": ev.title or ev.violation_type.replace("_", " ").title(),
                "category": ev.category or "general",
                "violation_type": ev.violation_type,
                "severity": ev.severity,
                "status": ev.status,
                "department_name": dept_name,
                "zone_name": zone_name,
                "camera_code": cam_code or "",
                "track_id": ev.track_id,
                "confidence": ev.confidence,
                "created_at": _ensure_utc(ev.created_at).isoformat(),
                "acknowledged_at": _ensure_utc(ev.acknowledged_at).isoformat() if ev.acknowledged_at else None,
                "resolved_at": _ensure_utc(ev.resolved_at).isoformat() if ev.resolved_at else None,
                "acknowledgement_time_seconds": ack_sec,
                "resolution_time_seconds": res_sec,
            }
        )

    return {
        "date_range": dr.to_dict(),
        "filters": {
            "department_id": department_id,
            "camera_id": camera_id,
            "severity": severity,
            "status": inc_status,
        },
        "total_incidents": total_rows,
        "resolved_incidents": stat_map["resolved"],  # Dismissed excluded
        "dismissed_incidents": stat_map["dismissed"],
        "by_category": [{"category": str(r.cat), "count": int(r.cnt or 0)} for r in cat_rows],
        "by_severity": sev_map,
        "by_status": stat_map,
        "by_department": [
            {"department_id": r.id, "department_name": r.department_name, "count": int(r.cnt or 0)}
            for r in dept_rows
        ],
        "by_camera": [
            {"camera_id": r.id, "camera_code": r.camera_code, "camera_name": r.camera_name, "count": int(r.cnt or 0)}
            for r in cam_rows
        ],
        "timing": {
            "acknowledged_sample_count": len([1 for s, e in ack_pairs if s and e and (_ensure_utc(e) - _ensure_utc(s)).total_seconds() >= 0]),
            "avg_acknowledgement_seconds": _avg_seconds(list(ack_pairs)),
            "resolved_sample_count": len([1 for s, e in res_pairs if s and e and (_ensure_utc(e) - _ensure_utc(s)).total_seconds() >= 0]),
            "avg_resolution_seconds": _avg_seconds(list(res_pairs)),
        },
        "records": {
            "items": items,
            "total": total_rows,
            "page": page,
            "page_size": page_size,
        },
    }
