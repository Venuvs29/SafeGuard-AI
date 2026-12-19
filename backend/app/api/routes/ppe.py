from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import Camera, PpeComplianceRecord, PpeDetection
from app.services.ppe_service import ppe_service

router = APIRouter(prefix="/ppe", tags=["PPE Detection"])


class PpeModelInfoResponse(BaseModel):
    status: str  # 'loaded' | 'pending' | 'unavailable'
    loaded: bool
    model_path: str | None = None
    device: str
    img_size: int
    conf_threshold: float
    confirm_frames: int = 3
    target_ppe_classes: list[str]
    target_ppe_items: list[str] = Field(default_factory=list)
    required_model_classes: list[str] = Field(default_factory=list)
    model_classes: list[str]
    supported_ppe_classes: list[str]
    unsupported_ppe_classes: list[str]
    supported_ppe_items: list[str] = Field(default_factory=list)
    unsupported_ppe_items: list[str] = Field(default_factory=list)
    supported_model_classes: list[str] = Field(default_factory=list)
    unsupported_model_classes: list[str] = Field(default_factory=list)
    helmet_supported: bool
    safety_vest_supported: bool
    safety_helmet_supported: bool = False
    safety_gloves_supported: bool = False
    safety_shoes_supported: bool = False
    reflective_safety_jacket_supported: bool = False
    rejected_non_ppe_classes: list[str] = Field(default_factory=list)
    assoc_min_containment: float
    assoc_uncertain_margin: float
    error: str | None = None


class StoredPpeDetectionRead(BaseModel):
    id: int
    camera_id: int
    track_id: int | None = None
    worker_id: int | None = None
    ppe_type: str
    confidence: float
    bounding_box: dict[str, Any] = Field(default_factory=dict)
    association_status: str
    association_score: float
    detected_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StoredPpeComplianceRead(BaseModel):
    id: int
    camera_id: int
    session_id: str | None = None
    track_id: int | None = None
    worker_id: int | None = None
    helmet_status: str
    safety_vest_status: str
    overall_status: str
    confidence_summary: dict[str, Any] = Field(default_factory=dict)
    model_name: str | None = None
    evaluated_at: datetime

    model_config = ConfigDict(from_attributes=True)


@router.get("/model-info", response_model=PpeModelInfoResponse)
async def get_ppe_model_info(load: bool = Query(default=True)):
    return await run_in_threadpool(ppe_service.get_model_info, load)


@router.get("/health")
async def ppe_health():
    info = await run_in_threadpool(ppe_service.get_model_info, False)
    return {
        "service": "ppe_detection",
        "status": info["status"],
        "loaded": info["loaded"],
        "supported_ppe_classes": info["supported_ppe_classes"],
        "unsupported_ppe_classes": info["unsupported_ppe_classes"],
        "supported_ppe_items": info["supported_ppe_items"],
        "unsupported_ppe_items": info["unsupported_ppe_items"],
        "supported_model_classes": info["supported_model_classes"],
        "unsupported_model_classes": info["unsupported_model_classes"],
        "error": info["error"],
    }


@router.get("/summary")
async def get_ppe_compliance_summary(
    camera_id: int | None = Query(default=None),
    department_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Honest DB-backed 4-PPE compliance summary (returns null rates when no records exist)."""
    info = await run_in_threadpool(ppe_service.get_model_info, False)
    stmt = select(PpeComplianceRecord)
    if camera_id is not None:
        stmt = stmt.where(PpeComplianceRecord.camera_id == camera_id)
    if department_id is not None:
        cam_ids = list(db.scalars(select(Camera.id).where(Camera.department_id == department_id)).all())
        stmt = stmt.where(PpeComplianceRecord.camera_id.in_(cam_ids or [-1]))
    rows = db.scalars(stmt.order_by(PpeComplianceRecord.evaluated_at.desc()).limit(500)).all()

    total = len(rows)
    compliant = sum(1 for r in rows if r.overall_status == "compliant")
    non_compliant = sum(1 for r in rows if r.overall_status == "non_compliant")
    uncertain = sum(1 for r in rows if r.overall_status == "uncertain")
    rate = round((compliant / (compliant + non_compliant)) * 100.0, 1) if (compliant + non_compliant) > 0 else None

    item_counts: dict[str, dict[str, int]] = {
        item: {"compliant": 0, "violation": 0, "uncertain": 0, "not_visible": 0, "model_unavailable": 0}
        for item in info["target_ppe_items"]
    }
    for r in rows:
        items_map = (r.confidence_summary or {}).get("items") or {}
        for item_name, counts in item_counts.items():
            st = (items_map.get(item_name) or {}).get("status")
            if st in counts:
                counts[st] += 1

    return {
        "model_status": info["status"],
        "model_loaded": info["loaded"],
        "supported_ppe_items": info["supported_ppe_items"],
        "unsupported_ppe_items": info["unsupported_ppe_items"],
        "total_records": total,
        "compliant_records": compliant,
        "non_compliant_records": non_compliant,
        "uncertain_records": uncertain,
        "compliance_rate_percent": rate,
        "by_item": item_counts,
    }


@router.post("/infer")
async def infer_ppe_only(
    camera_id: int = Form(...),
    frame: UploadFile = File(...),
    conf: float | None = Form(default=None),
    db: Session = Depends(get_db),
):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera {camera_id} not found.",
        )

    info = await run_in_threadpool(ppe_service.get_model_info, True)
    if info["status"] != "loaded":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=info["error"] or f"PPE detection model is {info['status']}.",
        )

    max_bytes = get_settings().max_upload_bytes
    allowed_types = {"image/jpeg", "image/jpg", "image/png", "image/webp", "application/octet-stream", ""}
    content_type = (frame.content_type or "").split(";")[0].strip().lower()
    if content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported frame content type '{content_type}'. Use JPEG, PNG, or WebP.",
        )

    image_bytes = await frame.read(max_bytes + 1)
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image frame is empty.")
    if len(image_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded image exceeds max allowed size ({max_bytes} bytes).",
        )

    try:
        raw_ppe, width, height, elapsed_ms = await run_in_threadpool(
            ppe_service.infer_image_bytes,
            image_bytes,
            conf,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"PPE inference failed: {type(exc).__name__}: {exc}",
        ) from exc

    now = datetime.now(timezone.utc)
    items = []
    for d in raw_ppe:
        bbox = {
            "x1": d.x1,
            "y1": d.y1,
            "x2": d.x2,
            "y2": d.y2,
            "width": round(max(0.0, d.x2 - d.x1), 1),
            "height": round(max(0.0, d.y2 - d.y1), 1),
        }
        row = PpeDetection(
            camera_id=cam.id,
            track_id=None,
            worker_id=None,
            ppe_type=d.ppe_type,
            confidence=d.confidence,
            bounding_box=bbox,
            association_status="unassociated",
            association_score=0.0,
            detected_at=now,
        )
        db.add(row)
        db.flush()
        items.append(
            {
                "id": row.id,
                "ppe_type": d.ppe_type,
                "raw_class_name": d.raw_class_name,
                "confidence": d.confidence,
                "bounding_box": bbox,
                "detected_at": now.isoformat(),
            }
        )
    db.commit()

    return {
        "camera_id": cam.id,
        "camera_code": cam.camera_code,
        "status": "loaded",
        "model_name": info["model_path"],
        "supported_ppe_classes": info["supported_ppe_classes"],
        "unsupported_ppe_classes": info["unsupported_ppe_classes"],
        "frame_width": width,
        "frame_height": height,
        "processing_time_ms": elapsed_ms,
        "detections": items,
    }


@router.get("/detections", response_model=list[StoredPpeDetectionRead])
def list_ppe_detections(
    camera_id: int | None = Query(default=None),
    ppe_type: str | None = Query(default=None),
    track_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(PpeDetection)
    if camera_id is not None:
        stmt = stmt.where(PpeDetection.camera_id == camera_id)
    if ppe_type:
        stmt = stmt.where(PpeDetection.ppe_type == ppe_type)
    if track_id is not None:
        stmt = stmt.where(PpeDetection.track_id == track_id)
    return list(
        db.scalars(
            stmt.order_by(PpeDetection.detected_at.desc(), PpeDetection.id.desc()).limit(limit)
        ).all()
    )


@router.get("/compliance-events", response_model=list[StoredPpeComplianceRead])
def list_ppe_compliance_events(
    camera_id: int | None = Query(default=None),
    overall_status: str | None = Query(default=None),
    track_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(PpeComplianceRecord)
    if camera_id is not None:
        stmt = stmt.where(PpeComplianceRecord.camera_id == camera_id)
    if overall_status:
        stmt = stmt.where(PpeComplianceRecord.overall_status == overall_status)
    if track_id is not None:
        stmt = stmt.where(PpeComplianceRecord.track_id == track_id)
    return list(
        db.scalars(
            stmt.order_by(
                PpeComplianceRecord.evaluated_at.desc(), PpeComplianceRecord.id.desc()
            ).limit(limit)
        ).all()
    )
