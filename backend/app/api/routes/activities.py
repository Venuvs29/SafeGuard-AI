from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database.session import get_db
from app.models.entities import ActivityDetection, ActivityRule, Camera, Department, Zone
from app.services.activity_service import activity_service, ensure_default_activity_rules

router = APIRouter(prefix="/activities", tags=["Unsafe Activity Detection"])

SeverityLiteral = Literal["warning", "critical", "emergency"]


class ActivityRuleRead(BaseModel):
    id: int
    activity_type: str
    display_name: str
    enabled: bool
    severity: str
    cooldown_seconds: float
    configuration: dict[str, Any] = Field(default_factory=dict)
    supported: bool = False
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ActivityRuleUpdate(BaseModel):
    enabled: bool | None = None
    severity: SeverityLiteral | None = None
    cooldown_seconds: float | None = Field(default=None, ge=1.0, le=300.0)
    configuration: dict[str, Any] | None = None


class ActivityDetectionRead(BaseModel):
    id: int
    camera_id: int
    camera_code: str = ""
    department_id: int
    department_name: str = ""
    zone_id: int
    zone_name: str = ""
    worker_id: int | None = None
    track_id: int | None = None
    session_id: str | None = None
    activity_type: str
    severity: str
    confidence: float
    verification_status: str
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)
    detected_at: datetime

    model_config = ConfigDict(from_attributes=True)


@router.get("/supported")
async def get_supported_activities(load: bool = Query(default=True)):
    return await run_in_threadpool(activity_service.get_capabilities, load)


@router.get("/status")
async def get_activity_monitoring_status(
    load: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    caps = await run_in_threadpool(activity_service.get_capabilities, load)
    rules = ensure_default_activity_rules(db)
    total_saved = db.scalar(select(func.count(ActivityDetection.id))) or 0
    return {
        **caps,
        "total_activity_detections": total_saved,
        "active_rule_count": sum(1 for r in rules if r.enabled),
        "auto_incident_escalation": "enabled_step_4_5",
    }


@router.get("/rules", response_model=list[ActivityRuleRead])
async def list_activity_rules(db: Session = Depends(get_db)):
    rules = ensure_default_activity_rules(db)
    caps = await run_in_threadpool(activity_service.get_capabilities, False)
    supported_types = {s["activity_type"] for s in caps["supported_activities"]}
    return [
        {
            "id": r.id,
            "activity_type": r.activity_type,
            "display_name": r.display_name,
            "enabled": r.enabled,
            "severity": r.severity,
            "cooldown_seconds": r.cooldown_seconds,
            "configuration": r.configuration or {},
            "supported": r.activity_type in supported_types,
            "updated_at": r.updated_at,
        }
        for r in rules
    ]


@router.put("/rules/{activity_type}", response_model=ActivityRuleRead)
async def update_activity_rule(
    activity_type: str,
    payload: ActivityRuleUpdate,
    db: Session = Depends(get_db),
):
    ensure_default_activity_rules(db)
    rule = db.scalar(select(ActivityRule).where(ActivityRule.activity_type == activity_type))
    if not rule:
        raise HTTPException(status_code=404, detail=f"Activity rule '{activity_type}' not found.")

    caps = await run_in_threadpool(activity_service.get_capabilities, False)
    supported_types = {s["activity_type"] for s in caps["supported_activities"]}
    is_supported = rule.activity_type in supported_types

    data = payload.model_dump(exclude_unset=True)
    if data.get("enabled") is True and not is_supported:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot enable '{rule.activity_type}': required AI model is unavailable.",
        )

    if "enabled" in data and data["enabled"] is not None:
        rule.enabled = data["enabled"]
    if "severity" in data and data["severity"] is not None:
        rule.severity = data["severity"]
    if "cooldown_seconds" in data and data["cooldown_seconds"] is not None:
        rule.cooldown_seconds = float(data["cooldown_seconds"])
    if "configuration" in data and data["configuration"] is not None:
        import math

        validated_cfg: dict[str, Any] = {}
        for k, v in data["configuration"].items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if not math.isfinite(float(v)):
                    raise HTTPException(status_code=400, detail=f"Configuration '{k}' must be finite.")
                validated_cfg[k] = v
            elif isinstance(v, bool) or v is None:
                validated_cfg[k] = v
            else:
                raise HTTPException(
                    status_code=400,
                    detail=f"Configuration '{k}' must be a numeric, boolean, or null value.",
                )
        merged = dict(rule.configuration or {})
        merged.update(validated_cfg)
        rule.configuration = merged

    rule.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rule)
    return {
        "id": rule.id,
        "activity_type": rule.activity_type,
        "display_name": rule.display_name,
        "enabled": rule.enabled,
        "severity": rule.severity,
        "cooldown_seconds": rule.cooldown_seconds,
        "configuration": rule.configuration or {},
        "supported": is_supported,
        "updated_at": rule.updated_at,
    }


@router.get("/history", response_model=list[ActivityDetectionRead])
def list_activity_history(
    camera_id: int | None = Query(default=None),
    department_id: int | None = Query(default=None),
    activity_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    track_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(ActivityDetection)
    if camera_id is not None:
        stmt = stmt.where(ActivityDetection.camera_id == camera_id)
    if department_id is not None:
        stmt = stmt.where(ActivityDetection.department_id == department_id)
    if activity_type:
        stmt = stmt.where(ActivityDetection.activity_type == activity_type)
    if severity:
        stmt = stmt.where(ActivityDetection.severity == severity)
    if verification_status:
        stmt = stmt.where(ActivityDetection.verification_status == verification_status)
    if track_id is not None:
        stmt = stmt.where(ActivityDetection.track_id == track_id)

    rows = db.scalars(
        stmt.order_by(ActivityDetection.detected_at.desc(), ActivityDetection.id.desc()).limit(limit)
    ).all()
    items = []
    for row in rows:
        cam = db.get(Camera, row.camera_id)
        dept = db.get(Department, row.department_id)
        zone = db.get(Zone, row.zone_id)
        items.append(
            {
                "id": row.id,
                "camera_id": row.camera_id,
                "camera_code": cam.camera_code if cam else "",
                "department_id": row.department_id,
                "department_name": dept.department_name if dept else "",
                "zone_id": row.zone_id,
                "zone_name": zone.zone_name if zone else "",
                "worker_id": row.worker_id,
                "track_id": row.track_id,
                "session_id": row.session_id,
                "activity_type": row.activity_type,
                "severity": row.severity,
                "confidence": row.confidence,
                "verification_status": row.verification_status,
                "evidence_metadata": row.evidence_metadata or {},
                "detected_at": row.detected_at,
            }
        )
    return items
