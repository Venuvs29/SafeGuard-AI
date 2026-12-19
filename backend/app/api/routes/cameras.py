import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.crypto import protect_camera_source
from app.database.session import get_db
from app.models.entities import Camera, Department, SafetyEvent, Worker, Zone
from app.schemas.safety import CameraCreate, CameraRead, CameraUpdate, PaginatedResponse
from app.schemas.vision import CameraSessionStatus, CameraStartRequest
from app.services.camera_service import camera_manager, sanitize_camera_source, validate_camera_source
from app.services.safety_service import (
    CLOSED_EVENT_STATUSES,
    highest_status,
    validate_zone_belongs_to_department,
)

router = APIRouter(prefix="/cameras", tags=["Cameras"])


def _serialize_camera(db: Session, cam: Camera) -> dict:
    dept = db.get(Department, cam.department_id)
    zone = db.get(Zone, cam.zone_id)
    worker_count = db.scalar(select(func.count(Worker.id)).where(Worker.zone_id == cam.zone_id)) or 0
    open_events = db.scalars(
        select(SafetyEvent).where(
            SafetyEvent.camera_id == cam.id,
            SafetyEvent.status.notin_(CLOSED_EVENT_STATUSES),
        )
    ).all()
    return {
        "id": cam.id,
        "camera_code": cam.camera_code,
        "camera_name": cam.camera_name,
        "department_id": cam.department_id,
        "department_name": dept.department_name if dept else "",
        "zone_id": cam.zone_id,
        "zone_name": zone.zone_name if zone else "",
        "camera_type": cam.camera_type,
        "camera_source": sanitize_camera_source(cam.camera_source),
        "status": cam.status,
        "worker_count": worker_count,
        "safety_status": highest_status(open_events),
        "created_at": cam.created_at,
    }


@router.get("", response_model=PaginatedResponse[CameraRead])
def list_cameras(
    department_id: int | None = Query(default=None),
    zone_id: int | None = Query(default=None),
    camera_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Camera)
    if department_id is not None:
        stmt = stmt.where(Camera.department_id == department_id)
    if zone_id is not None:
        stmt = stmt.where(Camera.zone_id == zone_id)
    if camera_status:
        stmt = stmt.where(Camera.status == camera_status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Camera.camera_code.ilike(like),
                Camera.camera_name.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Camera.department_id.asc(), Camera.zone_id.asc(), Camera.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_serialize_camera(db, cam) for cam in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", response_model=CameraRead, status_code=status.HTTP_201_CREATED)
def create_camera(payload: CameraCreate, db: Session = Depends(get_db)):
    validate_zone_belongs_to_department(db, payload.department_id, payload.zone_id)
    try:
        _, normalized_source, _ = validate_camera_source(
            payload.camera_source,
            allow_placeholder=True,
            allow_browser=True,
            resolve_dns=False,
        )
        stored_source = protect_camera_source(normalized_source)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    cam = Camera(
        camera_code=payload.camera_code.strip().upper(),
        camera_name=payload.camera_name.strip(),
        department_id=payload.department_id,
        zone_id=payload.zone_id,
        camera_type=payload.camera_type.strip(),
        camera_source=stored_source,
        status=payload.status,
    )
    db.add(cam)
    try:
        db.commit()
        db.refresh(cam)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Camera code already exists.",
        ) from exc
    return _serialize_camera(db, cam)


@router.put("/{camera_id}", response_model=CameraRead)
def update_camera(camera_id: int, payload: CameraUpdate, db: Session = Depends(get_db)):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")
    data = payload.model_dump(exclude_unset=True)
    next_dept = data.get("department_id", cam.department_id)
    next_zone = data.get("zone_id", cam.zone_id)
    validate_zone_belongs_to_department(db, next_dept, next_zone)
    cam.department_id = next_dept
    cam.zone_id = next_zone
    if "camera_code" in data and data["camera_code"] is not None:
        cam.camera_code = data["camera_code"].strip().upper()
    if "camera_name" in data and data["camera_name"] is not None:
        cam.camera_name = data["camera_name"].strip()
    if "camera_type" in data and data["camera_type"] is not None:
        cam.camera_type = data["camera_type"].strip()
    if "camera_source" in data and data["camera_source"] is not None:
        try:
            _, normalized_source, _ = validate_camera_source(
                data["camera_source"],
                allow_placeholder=True,
                allow_browser=True,
                resolve_dns=False,
            )
            cam.camera_source = protect_camera_source(normalized_source)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if "status" in data and data["status"] is not None:
        cam.status = data["status"]
    try:
        db.commit()
        db.refresh(cam)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Camera code conflicts with an existing camera.",
        ) from exc
    return _serialize_camera(db, cam)


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(camera_id: int, db: Session = Depends(get_db)):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")
    camera_manager.remove_session(camera_id)
    db.delete(cam)
    db.commit()


# ---------- Step 3: Camera Session Control & Status ----------
@router.post("/{camera_id}/start", response_model=CameraSessionStatus)
def start_camera_session(
    camera_id: int,
    payload: CameraStartRequest | None = None,
    db: Session = Depends(get_db),
):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")
    req = payload or CameraStartRequest()
    try:
        status_dict = camera_manager.start_session(
            cam,
            source_override=req.source_override,
            width=req.width,
            height=req.height,
            inference_fps=req.inference_fps,
            run_inference=req.run_inference,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return status_dict


@router.post("/{camera_id}/stop", response_model=CameraSessionStatus)
def stop_camera_session(camera_id: int, db: Session = Depends(get_db)):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")
    return camera_manager.stop_session(camera_id)


@router.get("/{camera_id}/status", response_model=CameraSessionStatus)
def get_camera_status(camera_id: int, db: Session = Depends(get_db)):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")
    return camera_manager.get_status(cam.id, cam.camera_code, cam.camera_source)


@router.get("/{camera_id}/stream")
async def stream_camera_mjpeg(camera_id: int):
    # Check camera existence in a short-lived DB session so StreamingResponse never leaks a DB connection
    with camera_manager._open_session() as db:
        cam = db.get(Camera, camera_id)
        if not cam:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {camera_id} not found.")

    async def frame_generator():
        idle_ticks = 0
        while True:
            st = camera_manager.get_status(camera_id)
            if not st.get("active"):
                idle_ticks += 1
                if idle_ticks >= 20:  # Exit cleanly ~5s after camera stops
                    break
                await asyncio.sleep(0.25)
                continue
            idle_ticks = 0
            jpeg = camera_manager.get_latest_jpeg(camera_id)
            if jpeg is None:
                await asyncio.sleep(0.25)
                continue
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            )
            await asyncio.sleep(0.15)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )
