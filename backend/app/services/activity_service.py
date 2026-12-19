"""Unsafe Activity Detection service (Step 4.4).

Strictly honest capability matrix based on ACTUAL loaded model classes:
- mobile_phone_usage: SUPPORTED if both 'person' and 'cell phone' exist in the loaded model.
- running: SUPPORTED via temporal ByteTrack center displacement (body-heights/sec) with stability guards.
- fall_detection: UNAVAILABLE (no pose-estimation or action-recognition model present).
- helmet / safety_vest / fire / smoke / machinery hazards: UNAVAILABLE in yolov8n.pt.

Does NOT escalate into safety_events/alerts (that is Step 4.5).
Never fabricates detections and keeps worker_id nullable.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import ActivityDetection, ActivityRule, Camera
from app.services.vision_service import RawDetection, vision_service

DEFAULT_ACTIVITY_RULES: list[dict[str, Any]] = [
    {
        "activity_type": "mobile_phone_usage",
        "display_name": "Mobile Phone Usage",
        "enabled": True,
        "severity": "warning",
        "cooldown_seconds": 15.0,
        "configuration": {
            "phone_conf_threshold": 0.35,
            "person_bbox_margin": 0.15,
            "min_frames": 2,
            "description": "Associates COCO 'cell phone' detections spatially with nearby tracked persons across consecutive frames.",
        },
    },
    {
        "activity_type": "running",
        "display_name": "Running (Temporal Motion)",
        "enabled": True,
        "severity": "warning",
        "cooldown_seconds": 15.0,
        "configuration": {
            "speed_threshold_body_heights_per_sec": 1.6,
            "min_consecutive_frames": 3,
            "min_dt_seconds": 0.08,
            "max_dt_seconds": 3.0,
            "description": "Estimates normalized speed in body-heights/sec from ByteTrack IDs (not calibrated meters/sec).",
        },
    },
    {
        "activity_type": "fall_detection",
        "display_name": "Human Fall Detection",
        "enabled": False,
        "severity": "emergency",
        "cooldown_seconds": 15.0,
        "configuration": {
            "requires_model": "Pose-estimation (e.g., YOLOv8-pose) or action-recognition model",
            "description": "Unavailable: standard bounding-box person detection cannot reliably distinguish falls from crouching or bending.",
        },
    },
]

UNAVAILABLE_ACTIVITIES: list[dict[str, str]] = [
    {
        "activity_type": "fall_detection",
        "display_name": "Human Fall Detection",
        "status": "unavailable",
        "reason": "No pose-estimation (e.g., YOLOv8-pose) or action-recognition model is present. Standard YOLO boxes cannot reliably detect falls.",
    },
    {
        "activity_type": "ppe_violation",
        "display_name": "Helmet / Safety Vest Violations",
        "status": "unavailable",
        "reason": "Pretrained yolov8n.pt lacks 'helmet' and 'safety_vest'. Custom PPE weights must be configured (see Step 4.2).",
    },
    {
        "activity_type": "fire_hazard",
        "display_name": "Fire Hazard Detection",
        "status": "unavailable",
        "reason": "Pretrained yolov8n.pt lacks 'fire' (COCO only contains 'fire hydrant'). Requires custom-trained hazard weights.",
    },
    {
        "activity_type": "smoke_hazard",
        "display_name": "Smoke Hazard Detection",
        "status": "unavailable",
        "reason": "Pretrained yolov8n.pt lacks 'smoke'. Requires custom-trained hazard weights.",
    },
    {
        "activity_type": "machinery_hazard",
        "display_name": "Industrial Machinery Proximity",
        "status": "unavailable",
        "reason": "Pretrained yolov8n.pt lacks generic industrial 'machinery'. Use Step 4.3 Safety Zone Monitoring polygons instead.",
    },
]


def ensure_default_activity_rules(db: Session) -> list[ActivityRule]:
    """Idempotently ensure default activity rules exist in SQLite."""
    changed = False
    for spec in DEFAULT_ACTIVITY_RULES:
        existing = db.scalar(
            select(ActivityRule).where(ActivityRule.activity_type == spec["activity_type"])
        )
        if not existing:
            db.add(
                ActivityRule(
                    activity_type=spec["activity_type"],
                    display_name=spec["display_name"],
                    enabled=spec["enabled"],
                    severity=spec["severity"],
                    cooldown_seconds=spec["cooldown_seconds"],
                    configuration=spec["configuration"],
                )
            )
            changed = True
    if changed:
        db.commit()
    return list(db.scalars(select(ActivityRule).order_by(ActivityRule.id.asc())).all())


def _expand_box(bbox: dict[str, float], margin_ratio: float) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = float(bbox["x1"]), float(bbox["y1"]), float(bbox["x2"]), float(bbox["y2"])
    w = max(1.0, x2 - x1)
    h = max(1.0, y2 - y1)
    mx = w * margin_ratio
    my = h * margin_ratio
    return (x1 - mx, y1 - my, x2 + mx, y2 + my)


def _center_inside(cx: float, cy: float, box: tuple[float, float, float, float]) -> bool:
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


@dataclass
class _MotionHistory:
    cx: float
    cy: float
    height: float
    ts: datetime
    fast_streak: int = 0


@dataclass
class _CameraActivityState:
    session_id: str | None = None
    phone_streaks: dict[int, int] = field(default_factory=dict)
    motion: dict[int, _MotionHistory] = field(default_factory=dict)
    cooldowns: dict[tuple[int, str], float] = field(default_factory=dict)


class UnsafeActivityService:
    """Thread-safe, camera- and session-isolated unsafe activity detector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[int, _CameraActivityState] = {}

    def reset_camera(self, camera_id: int) -> None:
        with self._lock:
            self._states.pop(camera_id, None)

    def get_capabilities(self, load_model: bool = False) -> dict[str, Any]:
        info = vision_service.get_model_info(load_if_needed=load_model)
        classes_lower = {c.strip().lower() for c in info.get("model_classes", [])}
        # If model isn't loaded yet, report conservatively rather than assuming classes!
        model_loaded = bool(info.get("loaded"))
        has_person = model_loaded and "person" in classes_lower
        has_cell_phone = model_loaded and "cell phone" in classes_lower

        supported = []
        unavailable = list(UNAVAILABLE_ACTIVITIES)

        if has_person and has_cell_phone:
            supported.append(
                {
                    "activity_type": "mobile_phone_usage",
                    "display_name": "Mobile Phone Usage",
                    "status": "supported",
                    "evidence_basis": "Spatial & temporal association of YOLO 'person' and 'cell phone' detections",
                }
            )
        else:
            unavailable.insert(
                0,
                {
                    "activity_type": "mobile_phone_usage",
                    "display_name": "Mobile Phone Usage",
                    "status": "unavailable" if model_loaded else "pending_model_load",
                    "reason": "Model not yet loaded or lacks 'person' / 'cell phone' classes.",
                },
            )

        if has_person:
            supported.append(
                {
                    "activity_type": "running",
                    "display_name": "Running (Temporal Motion)",
                    "status": "supported",
                    "evidence_basis": "Normalized ByteTrack displacement speed (body-heights/sec) over consecutive frames",
                }
            )
        else:
            unavailable.insert(
                0,
                {
                    "activity_type": "running",
                    "display_name": "Running (Temporal Motion)",
                    "status": "unavailable" if model_loaded else "pending_model_load",
                    "reason": "Requires loaded YOLO model supporting 'person' + ByteTrack tracking.",
                },
            )

        return {
            "model_loaded": model_loaded,
            "model_path": info.get("model_path"),
            "has_person_class": has_person,
            "has_cell_phone_class": has_cell_phone,
            "supported_activities": supported,
            "unavailable_activities": unavailable,
        }

    def evaluate_frame(
        self,
        db: Session,
        camera: Camera,
        session_id: str | None,
        raw_detections: list[RawDetection],
        active_tracks: list[dict[str, Any]],
        now: datetime | None = None,
        frame_is_stable: bool = True,
    ) -> list[dict[str, Any]]:
        ts = now or datetime.now(timezone.utc)
        mono_now = time.monotonic()

        rules_list = ensure_default_activity_rules(db)
        rules = {r.activity_type: r for r in rules_list}

        caps = self.get_capabilities(load_model=False)
        supported_types = {s["activity_type"] for s in caps["supported_activities"]}

        phone_rule = rules.get("mobile_phone_usage")
        run_rule = rules.get("running")

        emitted: list[dict[str, Any]] = []
        to_persist: list[ActivityDetection] = []

        with self._lock:
            state = self._states.get(camera.id)
            if state is None:
                state = _CameraActivityState(session_id=session_id)
                self._states[camera.id] = state
            elif session_id is not None and state.session_id is not None and state.session_id != session_id:
                # Session reset — isolate tracking IDs across camera restarts
                state = _CameraActivityState(session_id=session_id)
                self._states[camera.id] = state
            else:
                state.session_id = session_id

            active_tids = {int(t["track_id"]) for t in active_tracks if t.get("track_id") is not None}

            # ------------------------------------------------------------------
            # A. Mobile Phone Usage (requires actual 'person' + 'cell phone')
            # ------------------------------------------------------------------
            if (
                phone_rule
                and phone_rule.enabled
                and "mobile_phone_usage" in supported_types
            ):
                p_cfg = phone_rule.configuration or {}
                p_conf_min = float(p_cfg.get("phone_conf_threshold", 0.35))
                p_margin = float(p_cfg.get("person_bbox_margin", 0.15))
                p_min_frames = max(1, int(p_cfg.get("min_frames", 2)))

                phones = [
                    d
                    for d in raw_detections
                    if d.class_name.strip().lower() == "cell phone" and d.confidence >= p_conf_min
                ]

                matched_tids: dict[int, tuple[float, RawDetection]] = {}
                for phone in phones:
                    pcx = (phone.x1 + phone.x2) / 2.0
                    pcy = (phone.y1 + phone.y2) / 2.0
                    best_tid: int | None = None
                    best_dist = float("inf")
                    for tr in active_tracks:
                        tid = tr.get("track_id")
                        bbox = tr.get("bounding_box")
                        if tid is None or not bbox:
                            continue
                        expanded = _expand_box(bbox, p_margin)
                        if _center_inside(pcx, pcy, expanded):
                            tcx = (float(bbox["x1"]) + float(bbox["x2"])) / 2.0
                            tcy = (float(bbox["y1"]) + float(bbox["y2"])) / 2.0
                            dist = math.hypot(pcx - tcx, pcy - tcy)
                            if dist < best_dist:
                                best_dist = dist
                                best_tid = int(tid)
                    if best_tid is not None:
                        prev = matched_tids.get(best_tid)
                        if prev is None or phone.confidence > prev[0]:
                            matched_tids[best_tid] = (phone.confidence, phone)

                for tid in list(state.phone_streaks.keys()):
                    if tid not in matched_tids:
                        state.phone_streaks.pop(tid, None)

                for tid, (conf, phone_det) in matched_tids.items():
                    streak = state.phone_streaks.get(tid, 0) + 1
                    state.phone_streaks[tid] = streak
                    vstatus = "detected" if streak >= p_min_frames else "suspected"
                    evidence = {
                        "phone_confidence": conf,
                        "phone_bbox": {
                            "x1": phone_det.x1,
                            "y1": phone_det.y1,
                            "x2": phone_det.x2,
                            "y2": phone_det.y2,
                        },
                        "consecutive_frames": streak,
                        "required_frames": p_min_frames,
                        "person_bbox_margin": p_margin,
                        "session_id": session_id,
                    }
                    cd_key = (tid, "mobile_phone_usage")
                    last_emit = state.cooldowns.get(cd_key, 0.0)
                    # Always emit when transitioning into 'detected', else obey cooldown
                    if vstatus == "detected" and (mono_now - last_emit) >= phone_rule.cooldown_seconds:
                        state.cooldowns[cd_key] = mono_now
                        to_persist.append(
                            ActivityDetection(
                                camera_id=camera.id,
                                department_id=camera.department_id,
                                zone_id=camera.zone_id,
                                worker_id=None,
                                track_id=tid,
                                session_id=session_id,
                                activity_type="mobile_phone_usage",
                                severity=phone_rule.severity,
                                confidence=round(conf, 4),
                                verification_status="detected",
                                evidence_metadata=evidence,
                                detected_at=ts,
                            )
                        )
                    else:
                        emitted.append(
                            {
                                "id": None,
                                "camera_id": camera.id,
                                "track_id": tid,
                                "activity_type": "mobile_phone_usage",
                                "severity": phone_rule.severity,
                                "confidence": round(conf, 4),
                                "verification_status": vstatus,
                                "evidence_metadata": evidence,
                                "detected_at": ts.isoformat(),
                                "persisted": False,
                            }
                        )

            # ------------------------------------------------------------------
            # B. Running (Temporal ByteTrack motion — body-heights/sec)
            # ------------------------------------------------------------------
            if (
                run_rule
                and run_rule.enabled
                and "running" in supported_types
                and frame_is_stable
            ):
                r_cfg = run_rule.configuration or {}
                speed_thresh = float(r_cfg.get("speed_threshold_body_heights_per_sec", 1.6))
                min_frames = max(2, int(r_cfg.get("min_consecutive_frames", 3)))
                min_dt = float(r_cfg.get("min_dt_seconds", 0.08))
                max_dt = float(r_cfg.get("max_dt_seconds", 3.0))

                # Prune disappeared tracks
                for tid in list(state.motion.keys()):
                    if tid not in active_tids:
                        state.motion.pop(tid, None)

                for tr in active_tracks:
                    tid_raw = tr.get("track_id")
                    bbox = tr.get("bounding_box")
                    if tid_raw is None or not bbox:
                        continue
                    tid = int(tid_raw)
                    cx = (float(bbox["x1"]) + float(bbox["x2"])) / 2.0
                    cy = (float(bbox["y1"]) + float(bbox["y2"])) / 2.0
                    h = max(20.0, float(bbox["y2"]) - float(bbox["y1"]))

                    prev = state.motion.get(tid)
                    if prev is None:
                        state.motion[tid] = _MotionHistory(cx=cx, cy=cy, height=h, ts=ts, fast_streak=0)
                        continue

                    dt = (ts - prev.ts).total_seconds()
                    if dt < min_dt:
                        continue
                    if dt > max_dt:
                        state.motion[tid] = _MotionHistory(cx=cx, cy=cy, height=h, ts=ts, fast_streak=0)
                        continue

                    avg_h = (h + prev.height) / 2.0
                    disp_px = math.hypot(cx - prev.cx, cy - prev.cy)
                    norm_speed = (disp_px / avg_h) / dt  # body-heights per second

                    if norm_speed >= speed_thresh:
                        streak = prev.fast_streak + 1
                        state.motion[tid] = _MotionHistory(cx=cx, cy=cy, height=h, ts=ts, fast_streak=streak)
                        vstatus = "detected" if streak >= min_frames else "suspected"
                        conf = round(min(0.99, float(tr.get("confidence", 0.8))), 4)
                        evidence = {
                            "speed_body_heights_per_sec": round(norm_speed, 3),
                            "threshold": speed_thresh,
                            "displacement_px": round(disp_px, 1),
                            "dt_seconds": round(dt, 3),
                            "consecutive_frames": streak,
                            "required_frames": min_frames,
                            "session_id": session_id,
                            "note": "Normalized body-height speed (camera not homography-calibrated).",
                        }
                        cd_key = (tid, "running")
                        last_emit = state.cooldowns.get(cd_key, 0.0)
                        if vstatus == "detected" and (mono_now - last_emit) >= run_rule.cooldown_seconds:
                            state.cooldowns[cd_key] = mono_now
                            to_persist.append(
                                ActivityDetection(
                                    camera_id=camera.id,
                                    department_id=camera.department_id,
                                    zone_id=camera.zone_id,
                                    worker_id=None,
                                    track_id=tid,
                                    session_id=session_id,
                                    activity_type="running",
                                    severity=run_rule.severity,
                                    confidence=conf,
                                    verification_status="detected",
                                    evidence_metadata=evidence,
                                    detected_at=ts,
                                )
                            )
                        else:
                            emitted.append(
                                {
                                    "id": None,
                                    "camera_id": camera.id,
                                    "track_id": tid,
                                    "activity_type": "running",
                                    "severity": run_rule.severity,
                                    "confidence": conf,
                                    "verification_status": vstatus,
                                    "evidence_metadata": evidence,
                                    "detected_at": ts.isoformat(),
                                    "persisted": False,
                                }
                            )
                    else:
                        state.motion[tid] = _MotionHistory(cx=cx, cy=cy, height=h, ts=ts, fast_streak=0)

        for row in to_persist:
            db.add(row)
            db.flush()
            emitted.append(
                {
                    "id": row.id,
                    "camera_id": row.camera_id,
                    "track_id": row.track_id,
                    "activity_type": row.activity_type,
                    "severity": row.severity,
                    "confidence": row.confidence,
                    "verification_status": row.verification_status,
                    "evidence_metadata": row.evidence_metadata,
                    "detected_at": row.detected_at.isoformat(),
                    "persisted": True,
                }
            )

        return emitted


activity_service = UnsafeActivityService()
