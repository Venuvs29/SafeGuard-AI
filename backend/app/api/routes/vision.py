from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.database.session import get_db
from app.models.entities import Camera, Detection, PersonTrack
from app.schemas.vision import (
    CameraTracksResponse,
    InferenceResponse,
    ModelInfoResponse,
    StoredDetectionRead,
)
from app.services.activity_service import activity_service
from app.services.camera_service import ws_hub
from app.services.incident_service import incident_service
from app.services.ppe_service import associate_ppe_with_persons, ppe_service
from app.services.tracking_service import tracking_manager
from app.services.vision_service import vision_service
from app.services.zone_monitoring_service import zone_monitor

router = APIRouter(tags=["Vision & AI Inference"])


@router.get("/vision/model-info", response_model=ModelInfoResponse)
async def get_model_info(load: bool = Query(default=True, description="Attempt loading model weights to verify supported classes")):
    return await run_in_threadpool(vision_service.get_model_info, load)


@router.post("/vision/infer", response_model=InferenceResponse)
async def infer_frame(
    camera_id: int = Form(...),
    frame: UploadFile = File(...),
    conf: float | None = Form(default=None),
    track: bool = Form(default=True),
    db: Session = Depends(get_db),
):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera {camera_id} not found.",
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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image frame is empty.",
        )
    if len(image_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded image exceeds max allowed size ({max_bytes} bytes).",
        )

    try:
        raw_dets, width, height, elapsed_ms = await run_in_threadpool(
            vision_service.infer_image_bytes,
            image_bytes,
            conf,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"YOLO inference failed: {type(exc).__name__}: {exc}",
        ) from exc

    now = datetime.now(timezone.utc)
    use_tracking = bool(track and get_settings().tracking_enabled)

    track_out = None
    if use_tracking:
        track_out = tracking_manager.update(cam.id, raw_dets, now=now, db=db)

    response_items = []
    persisted_count = 0
    for idx, d in enumerate(raw_dets):
        bbox = {
            "x1": d.x1,
            "y1": d.y1,
            "x2": d.x2,
            "y2": d.y2,
            "width": round(d.x2 - d.x1, 1),
            "height": round(d.y2 - d.y1, 1),
        }
        tid = track_out.detection_track_ids.get(idx) if track_out else None
        should_persist = (
            True if not track_out else (idx in track_out.should_persist_detection_indices)
        )
        det_id: int | None = None
        if should_persist:
            row = Detection(
                camera_id=cam.id,
                worker_id=None,  # Tracking IDs are NOT registered worker identities
                track_id=tid,
                class_name=d.class_name,
                confidence=d.confidence,
                bounding_box=bbox,
                detected_at=now,
            )
            db.add(row)
            db.flush()
            det_id = row.id
            persisted_count += 1

        response_items.append(
            {
                "detection_id": det_id,
                "track_id": tid,
                "class_name": d.class_name,
                "confidence": d.confidence,
                "bounding_box": bbox,
                "detected_at": now,
            }
        )
    db.commit()

    worker_count = sum(1 for d in raw_dets if d.class_name.lower() == "person")
    info = vision_service.get_model_info(load_if_needed=False)

    # Step 4.2+: Run separate 4-PPE YOLO model ONLY if actually configured & loaded
    ppe_info = await run_in_threadpool(ppe_service.get_model_info, True)
    ppe_status = ppe_info["status"]
    ppe_detections_out: list[dict] = []
    person_compliance_out: list[dict] = []
    if ppe_status == "loaded":
        try:
            raw_ppe, _pw, _ph, _pms = await run_in_threadpool(
                ppe_service.infer_image_bytes,
                image_bytes,
                None,
            )
            active_tracks_for_assoc = track_out.active_tracks if track_out else []
            assoc, comp = associate_ppe_with_persons(
                raw_ppe,
                active_tracks_for_assoc,
                ppe_info.get("supported_ppe_items") or ppe_info["supported_ppe_classes"],
                supported_model_classes=ppe_info.get("supported_model_classes"),
                frame_width=width,
                frame_height=height,
                camera_id=cam.id,
                timestamp=now.isoformat(),
            )
            comp = ppe_service.smoother.update(cam.id, comp)
            ppe_service.persist_results(
                db,
                cam.id,
                track_out.session_id if track_out else None,
                assoc,
                comp,
                now=now,
            )
            db.commit()
            ppe_detections_out = [
                {
                    "ppe_type": a.ppe_type,
                    "raw_class_name": a.raw_class_name,
                    "confidence": a.confidence,
                    "bounding_box": a.bounding_box,
                    "track_id": a.track_id,
                    "association_status": a.association_status,
                    "association_score": a.association_score,
                }
                for a in assoc
            ]
            person_compliance_out = [
                {
                    "track_id": c.track_id,
                    "helmet_status": c.helmet_status,
                    "safety_vest_status": c.safety_vest_status,
                    "overall_status": c.overall_status,
                    "helmet_confidence": c.helmet_confidence,
                    "safety_vest_confidence": c.safety_vest_confidence,
                    "gloves_status": c.gloves_status,
                    "shoes_status": c.shoes_status,
                    "reflective_jacket_status": c.reflective_jacket_status,
                    "gloves_confidence": c.gloves_confidence,
                    "shoes_confidence": c.shoes_confidence,
                    "reflective_jacket_confidence": c.reflective_jacket_confidence,
                    "items": c.items,
                    "confirmed_violations": c.confirmed_violations,
                    "visibility_status": c.visibility_status,
                    "camera_id": cam.id,
                    "timestamp": now.isoformat(),
                    "notes": c.notes,
                }
                for c in comp
            ]
        except Exception as ppe_exc:
            import logging

            logging.getLogger("worker_safety_ai.vision").warning("PPE inference failed: %s", ppe_exc)
            ppe_status = "unavailable"

    # Step 4.3: Evaluate active polygon safety zones for THIS camera using tracked persons
    zone_payloads, inside_by_zone, zone_events_out = zone_monitor.evaluate_frame(
        db=db,
        camera=cam,
        session_id=track_out.session_id if track_out else None,
        active_tracks=track_out.active_tracks if track_out else [],
        frame_width=width,
        frame_height=height,
        now=now,
    )
    if zone_events_out:
        db.commit()

    # Step 4.4: Evaluate supported unsafe activities (mobile_phone_usage, running)
    activity_out = activity_service.evaluate_frame(
        db=db,
        camera=cam,
        session_id=track_out.session_id if track_out else None,
        raw_detections=raw_dets,
        active_tracks=track_out.active_tracks if track_out else [],
        now=now,
    )
    if any(a.get("persisted") for a in activity_out):
        db.commit()

    # Step 4.5: Automatically create validated incidents + alerts from confirmed detections
    for act in activity_out:
        if act.get("verification_status") == "detected":
            incident_service.create_from_activity(db, cam, act)
    if ppe_status == "loaded":
        for comp in person_compliance_out:
            incident_service.create_from_ppe_compliance(db, cam, ppe_status, comp)

    response_payload = {
        "camera_id": cam.id,
        "camera_code": cam.camera_code,
        "model_name": info["model_path"],
        "device": info["device"],
        "worker_count": worker_count,
        "detection_count": len(response_items),
        "tracking_enabled": use_tracking,
        "tracker_name": "bytetrack" if use_tracking else "none",
        "session_id": track_out.session_id if track_out else None,
        "active_person_count": track_out.active_person_count if track_out else worker_count,
        "unique_person_count": track_out.unique_person_count if track_out else 0,
        "active_tracks": track_out.active_tracks if track_out else [],
        "persisted_detection_count": persisted_count,
        "ppe_status": ppe_status,
        "ppe_model_name": ppe_info["model_path"],
        "ppe_detections": ppe_detections_out,
        "person_ppe_compliance": person_compliance_out,
        "safety_zones": zone_payloads,
        "zone_occupants": {str(k): v for k, v in inside_by_zone.items()},
        "zone_events": zone_events_out,
        "activity_detections": activity_out,
        "detections": response_items,
        "frame_width": width,
        "frame_height": height,
        "frame_timestamp": now,
        "processing_time_ms": elapsed_ms,
        "supported_classes": info["supported_target_classes"],
        "unsupported_classes": info["unsupported_target_classes"],
    }

    # Broadcast strictly to listeners of this camera_id
    ws_payload = {
        "type": "inference",
        "data": {
            **response_payload,
            "frame_timestamp": now.isoformat(),
            "detections": [
                {**item, "detected_at": item["detected_at"].isoformat()}
                for item in response_items
            ],
        },
    }
    await ws_hub.broadcast(cam.id, ws_payload)
    return response_payload


@router.get("/vision/detections", response_model=list[StoredDetectionRead])
def list_detections(
    camera_id: int | None = Query(default=None),
    class_name: str | None = Query(default=None),
    track_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    stmt = select(Detection)
    if camera_id is not None:
        stmt = stmt.where(Detection.camera_id == camera_id)
    if class_name:
        stmt = stmt.where(Detection.class_name == class_name)
    if track_id is not None:
        stmt = stmt.where(Detection.track_id == track_id)
    rows = db.scalars(
        stmt.order_by(Detection.detected_at.desc(), Detection.id.desc()).limit(limit)
    ).all()
    return list(rows)


@router.get("/cameras/{camera_id}/tracks", response_model=CameraTracksResponse)
def get_camera_tracks(
    camera_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera {camera_id} not found.",
        )
    summary = tracking_manager.get_summary(camera_id)
    stored = db.scalars(
        select(PersonTrack)
        .where(PersonTrack.camera_id == camera_id)
        .order_by(PersonTrack.last_seen_at.desc(), PersonTrack.id.desc())
        .limit(limit)
    ).all()
    return {
        "camera_id": cam.id,
        "camera_code": cam.camera_code,
        **summary,
        "stored_tracks": list(stored),
    }


@router.post("/cameras/{camera_id}/tracking/reset")
def reset_camera_tracking(camera_id: int, db: Session = Depends(get_db)):
    cam = db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera {camera_id} not found.",
        )
    new_session_id = tracking_manager.reset_camera(camera_id, db=db)
    zone_monitor.reset_camera(camera_id)
    activity_service.reset_camera(camera_id)
    ppe_service.reset_camera(camera_id)
    return {
        "camera_id": cam.id,
        "camera_code": cam.camera_code,
        "tracker_name": "bytetrack",
        "reset": True,
        "next_session_id": new_session_id,
    }


@router.websocket("/ws/cameras/{camera_id}")
async def camera_websocket(websocket: WebSocket, camera_id: int):
    from app.core.security import (
        authenticate_request_headers,
        is_auth_required,
        is_ws_origin_allowed,
        ticket_store,
    )

    cfg = get_settings()
    if not is_ws_origin_allowed(websocket.headers.get("origin"), cfg):
        await websocket.close(code=1008, reason="Origin not allowed.")
        return

    user = authenticate_request_headers(
        websocket.headers.get("authorization"),
        websocket.headers.get("x-api-key"),
        cfg,
    )
    if user is None:
        ticket = websocket.query_params.get("ticket", "")
        if ticket:
            user = ticket_store.consume(ticket, camera_id=camera_id, purpose="ws")

    if user is None and is_auth_required(cfg):
        await websocket.close(code=1008, reason="Authentication required.")
        return

    await ws_hub.connect(camera_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_hub.disconnect(camera_id, websocket)
    except Exception:
        ws_hub.disconnect(camera_id, websocket)
