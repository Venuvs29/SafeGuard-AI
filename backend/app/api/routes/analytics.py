"""REST API routes for Step 5 – Reports & Analytics + CSV/Excel/PDF exports."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Camera, Department
from app.services import analytics_service as svc
from app.services.export_service import (
    _build_report_bundle,
    generate_csv_bytes,
    generate_pdf_bytes,
    generate_xlsx_bytes,
)

router = APIRouter(prefix="/analytics", tags=["Reports & Analytics"])

VALID_EXPORT_FORMATS = {"csv", "xlsx", "pdf"}
VALID_EXPORT_SECTIONS = {"overview", "departments", "safety-zones", "activities", "ppe", "incidents"}


@router.get("/overview")
def analytics_overview(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(db, department_id=department_id, camera_id=camera_id)
    return svc.get_overview(db, dr, department_id=department_id, camera_id=camera_id)


@router.get("/trends")
def analytics_trends(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(db, department_id=department_id, camera_id=camera_id)
    return svc.get_trends(db, dr, department_id=department_id, camera_id=camera_id)


@router.get("/departments")
def analytics_departments(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(db, department_id=department_id)
    return svc.get_department_analytics(db, dr, department_id=department_id)


@router.get("/safety-zones")
def analytics_safety_zones(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    zone_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(
        db, department_id=department_id, camera_id=camera_id, zone_type=zone_type
    )
    return svc.get_safety_zone_analytics(
        db,
        dr,
        department_id=department_id,
        camera_id=camera_id,
        zone_type=zone_type,
        page=page,
        page_size=page_size,
    )


@router.get("/activities")
def analytics_activities(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(db, department_id=department_id, camera_id=camera_id)
    return svc.get_activity_analytics(db, dr, department_id=department_id, camera_id=camera_id)


@router.get("/ppe")
def analytics_ppe(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(db, department_id=department_id, camera_id=camera_id)
    return svc.get_ppe_analytics(db, dr, department_id=department_id, camera_id=camera_id)


@router.get("/incidents")
def analytics_incidents(
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    severity: str | None = Query(default=None),
    inc_status: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(
        db,
        department_id=department_id,
        camera_id=camera_id,
        severity=severity,
        inc_status=inc_status,
    )
    return svc.get_incident_analytics(
        db,
        dr,
        department_id=department_id,
        camera_id=camera_id,
        severity=severity,
        inc_status=inc_status,
        page=page,
        page_size=page_size,
    )


@router.get("/export")
def export_analytics_report(
    format: str = Query(default="csv"),
    section: str = Query(default="overview"),
    range: str = Query(default="30d"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    department_id: int | None = Query(default=None),
    camera_id: int | None = Query(default=None),
    zone_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    inc_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> Response:
    fmt = format.strip().lower()
    sec = section.strip().lower()
    if fmt not in VALID_EXPORT_FORMATS:
        raise HTTPException(status_code=400, detail="Invalid export format. Allowed: csv, xlsx, pdf.")
    if sec not in VALID_EXPORT_SECTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid section '{section}'. Allowed: {', '.join(sorted(VALID_EXPORT_SECTIONS))}.",
        )

    dr = svc.resolve_date_range(range, start_date, end_date)
    svc.validate_optional_filters(
        db,
        department_id=department_id,
        camera_id=camera_id,
        zone_type=zone_type,
        severity=severity,
        inc_status=inc_status,
    )

    filter_parts: list[str] = []
    if department_id is not None:
        dept = db.get(Department, department_id)
        filter_parts.append(f"Department: {dept.department_name if dept else department_id}")
    if camera_id is not None:
        cam = db.get(Camera, camera_id)
        filter_parts.append(f"Camera: {cam.camera_code if cam else camera_id}")
    if zone_type:
        filter_parts.append(f"Zone Type: {zone_type}")
    if severity:
        filter_parts.append(f"Severity: {severity}")
    if inc_status:
        filter_parts.append(f"Status: {inc_status}")

    overview = svc.get_overview(db, dr, department_id=department_id, camera_id=camera_id)
    departments = svc.get_department_analytics(db, dr, department_id=department_id)
    zones = svc.get_safety_zone_analytics(
        db, dr, department_id=department_id, camera_id=camera_id, zone_type=zone_type, page=1, page_size=200
    )
    activities = svc.get_activity_analytics(db, dr, department_id=department_id, camera_id=camera_id)
    ppe = svc.get_ppe_analytics(db, dr, department_id=department_id, camera_id=camera_id)
    incidents = svc.get_incident_analytics(
        db,
        dr,
        department_id=department_id,
        camera_id=camera_id,
        severity=severity,
        inc_status=inc_status,
        page=1,
        page_size=200,
    )

    bundle = _build_report_bundle(
        overview,
        departments,
        zones,
        activities,
        ppe,
        incidents,
        section=sec,
        filter_summary=" | ".join(filter_parts),
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"worker_safety_report_{sec}_{dr.start_date.isoformat()}_to_{dr.end_date.isoformat()}_{stamp}.{fmt}"

    if fmt == "csv":
        data = generate_csv_bytes(bundle)
        media = "text/csv; charset=utf-8"
    elif fmt == "xlsx":
        data = generate_xlsx_bytes(bundle)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        data = generate_pdf_bytes(bundle)
        media = "application/pdf"

    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
