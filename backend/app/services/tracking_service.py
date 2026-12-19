"""Per-camera Ultralytics ByteTrack person tracking service (Step 4.1).

Each camera_id owns an isolated BYTETracker instance so tracking IDs never mix
across cameras and cleanly reset when a camera stops or restarts.

Tracking IDs are temporary camera-session IDs — NOT registered worker identities.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import PersonTrack
from app.services.vision_service import RawDetection


class _BoxesAdapter:
    """Minimal NumPy-backed boxes object compatible with Ultralytics BYTETracker.update()."""

    def __init__(self, xywh: np.ndarray, conf: np.ndarray, cls: np.ndarray) -> None:
        self.xywh = xywh.astype(np.float32)
        self.conf = conf.astype(np.float32)
        self.cls = cls.astype(np.float32)

    @property
    def xyxy(self) -> np.ndarray:
        if len(self.xywh) == 0:
            return np.empty((0, 4), dtype=np.float32)
        cx, cy, w, h = self.xywh[:, 0], self.xywh[:, 1], self.xywh[:, 2], self.xywh[:, 3]
        return np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, mask: Any) -> _BoxesAdapter:
        return _BoxesAdapter(self.xywh[mask], self.conf[mask], self.cls[mask])


@dataclass
class TrackMeta:
    track_id: int
    confidence: float
    bounding_box: dict[str, float]
    frames_seen: int
    first_seen_at: datetime
    last_seen_at: datetime
    last_db_write_mono: float = 0.0
    status: str = "active"


@dataclass
class CameraTrackState:
    camera_id: int
    session_id: str
    tracker: Any
    lock: threading.Lock = field(default_factory=threading.Lock)
    tracks: dict[int, TrackMeta] = field(default_factory=dict)
    unique_ids: set[int] = field(default_factory=set)
    active_ids: set[int] = field(default_factory=set)
    last_frame_at: datetime | None = None
    last_non_person_db_write_mono: float = 0.0


@dataclass
class TrackingFrameOutput:
    session_id: str
    tracker_name: str
    detection_track_ids: dict[int, int]  # index in raw_dets -> track_id
    active_person_count: int
    unique_person_count: int
    active_tracks: list[dict[str, Any]]
    should_persist_detection_indices: set[int]


def _make_tracker_args() -> SimpleNamespace:
    s = get_settings()
    return SimpleNamespace(
        track_high_thresh=s.tracking_high_thresh,
        track_low_thresh=s.tracking_low_thresh,
        new_track_thresh=s.tracking_new_thresh,
        track_buffer=s.tracking_buffer,
        match_thresh=s.tracking_match_thresh,
        fuse_score=True,
    )


def _create_byte_tracker() -> Any:
    from ultralytics.trackers.byte_tracker import BYTETracker

    return BYTETracker(_make_tracker_args())


class CameraTrackingManager:
    """Thread-safe manager maintaining one ByteTrack instance per camera."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[int, CameraTrackState] = {}

    def _get_or_create_state(self, camera_id: int) -> CameraTrackState:
        with self._lock:
            state = self._states.get(camera_id)
            if state is None:
                state = CameraTrackState(
                    camera_id=camera_id,
                    session_id=f"trk-{camera_id}-{uuid.uuid4().hex[:8]}",
                    tracker=_create_byte_tracker(),
                )
                self._states[camera_id] = state
            return state

    def reset_camera(self, camera_id: int, db: Session | None = None) -> str:
        """Reset tracker state and mark any open DB tracks for this camera as ended."""
        with self._lock:
            prev = self._states.pop(camera_id, None)
            new_session_id = f"trk-{camera_id}-{uuid.uuid4().hex[:8]}"

        if db is not None:
            stmt = (
                update(PersonTrack)
                .where(PersonTrack.camera_id == camera_id, PersonTrack.status != "ended")
                .values(status="ended")
            )
            if prev is not None:
                stmt = (
                    update(PersonTrack)
                    .where(
                        PersonTrack.camera_id == camera_id,
                        PersonTrack.session_id == prev.session_id,
                        PersonTrack.status != "ended",
                    )
                    .values(status="ended")
                )
            db.execute(stmt)
            db.commit()
        return new_session_id

    def get_summary(self, camera_id: int) -> dict[str, Any]:
        with self._lock:
            state = self._states.get(camera_id)
            if state is None:
                return {
                    "tracker_name": "bytetrack",
                    "session_id": None,
                    "active_track_count": 0,
                    "unique_person_count": 0,
                    "active_tracks": [],
                }
        with state.lock:
            active_list = [
                self._serialize_track(state.tracks[tid])
                for tid in sorted(state.active_ids)
                if tid in state.tracks
            ]
            return {
                "tracker_name": "bytetrack",
                "session_id": state.session_id,
                "active_track_count": len(state.active_ids),
                "unique_person_count": len(state.unique_ids),
                "active_tracks": active_list,
            }

    @staticmethod
    def _serialize_track(meta: TrackMeta) -> dict[str, Any]:
        return {
            "track_id": meta.track_id,
            "class_name": "person",
            "confidence": meta.confidence,
            "bounding_box": meta.bounding_box,
            "frames_seen": meta.frames_seen,
            "status": meta.status,
            "first_seen_at": meta.first_seen_at.isoformat(),
            "last_seen_at": meta.last_seen_at.isoformat(),
        }

    def update(
        self,
        camera_id: int,
        raw_detections: list[RawDetection],
        now: datetime | None = None,
        db: Session | None = None,
    ) -> TrackingFrameOutput:
        """Track ONLY 'person' detections via ByteTrack; preserve non-person detections untouched."""
        ts = now or datetime.now(timezone.utc)
        mono_now = time.monotonic()
        log_interval = max(0.5, get_settings().tracking_db_log_interval_seconds)

        state = self._get_or_create_state(camera_id)
        person_orig_indices: list[int] = []
        xywh_rows: list[list[float]] = []
        conf_rows: list[float] = []
        cls_rows: list[float] = []

        for orig_idx, det in enumerate(raw_detections):
            if det.class_name.strip().lower() == "person":
                w = max(0.0, det.x2 - det.x1)
                h = max(0.0, det.y2 - det.y1)
                cx = det.x1 + w / 2.0
                cy = det.y1 + h / 2.0
                person_orig_indices.append(orig_idx)
                xywh_rows.append([cx, cy, w, h])
                conf_rows.append(det.confidence)
                cls_rows.append(0.0)

        det_track_map: dict[int, int] = {}
        should_persist_indices: set[int] = set()
        tracks_to_upsert: list[TrackMeta] = []

        with state.lock:
            state.last_frame_at = ts
            if xywh_rows:
                boxes = _BoxesAdapter(
                    np.asarray(xywh_rows, dtype=np.float32),
                    np.asarray(conf_rows, dtype=np.float32),
                    np.asarray(cls_rows, dtype=np.float32),
                )
                tracked = state.tracker.update(boxes, img=None)
            else:
                empty_boxes = _BoxesAdapter(
                    np.empty((0, 4), dtype=np.float32),
                    np.empty((0,), dtype=np.float32),
                    np.empty((0,), dtype=np.float32),
                )
                tracked = state.tracker.update(empty_boxes, img=None)

            current_active: set[int] = set()
            if tracked is not None and len(tracked) > 0:
                for row in tracked:
                    # [x1, y1, x2, y2, track_id, score, cls, idx]
                    x1, y1, x2, y2 = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                    track_id = int(row[4])
                    score = round(float(row[5]), 4)
                    sub_idx = int(row[7])
                    if 0 <= sub_idx < len(person_orig_indices):
                        orig_idx = person_orig_indices[sub_idx]
                        det_track_map[orig_idx] = track_id

                    bbox = {
                        "x1": round(x1, 1),
                        "y1": round(y1, 1),
                        "x2": round(x2, 1),
                        "y2": round(y2, 1),
                        "width": round(max(0.0, x2 - x1), 1),
                        "height": round(max(0.0, y2 - y1), 1),
                    }
                    current_active.add(track_id)
                    state.unique_ids.add(track_id)

                    meta = state.tracks.get(track_id)
                    is_new = meta is None
                    if is_new:
                        meta = TrackMeta(
                            track_id=track_id,
                            confidence=score,
                            bounding_box=bbox,
                            frames_seen=1,
                            first_seen_at=ts,
                            last_seen_at=ts,
                            last_db_write_mono=0.0,
                            status="active",
                        )
                        state.tracks[track_id] = meta
                    else:
                        meta.confidence = score
                        meta.bounding_box = bbox
                        meta.frames_seen += 1
                        meta.last_seen_at = ts
                        meta.status = "active"

                    # Throttle SQLite writes: always log first sighting, else once per interval
                    if is_new or (mono_now - meta.last_db_write_mono) >= log_interval:
                        meta.last_db_write_mono = mono_now
                        tracks_to_upsert.append(meta)
                        if 0 <= sub_idx < len(person_orig_indices):
                            should_persist_indices.add(person_orig_indices[sub_idx])

            # Mark previously active tracks not in this frame as lost (do not delete from unique_ids)
            lost_ids = state.active_ids - current_active
            for lid in lost_ids:
                if lid in state.tracks:
                    state.tracks[lid].status = "lost"
            state.active_ids = current_active

            # Throttle non-person detections mildly to avoid flooding DB
            has_non_person = any(i not in person_orig_indices for i in range(len(raw_detections)))
            if has_non_person and (mono_now - state.last_non_person_db_write_mono) >= log_interval:
                state.last_non_person_db_write_mono = mono_now
                for i in range(len(raw_detections)):
                    if i not in person_orig_indices:
                        should_persist_indices.add(i)

            active_tracks_out = [
                self._serialize_track(state.tracks[tid])
                for tid in sorted(state.active_ids)
                if tid in state.tracks
            ]
            session_id = state.session_id
            unique_count = len(state.unique_ids)
            active_count = len(state.active_ids)

        # Persist aggregated PersonTrack summaries (1 row per unique track per session)
        if db is not None and (tracks_to_upsert or lost_ids):
            for meta in tracks_to_upsert:
                existing = db.scalar(
                    select(PersonTrack).where(
                        PersonTrack.camera_id == camera_id,
                        PersonTrack.session_id == session_id,
                        PersonTrack.track_id == meta.track_id,
                    )
                )
                if existing is None:
                    db.add(
                        PersonTrack(
                            camera_id=camera_id,
                            session_id=session_id,
                            track_id=meta.track_id,
                            class_name="person",
                            last_confidence=meta.confidence,
                            last_bounding_box=meta.bounding_box,
                            frame_count=meta.frames_seen,
                            status="active",
                            first_seen_at=meta.first_seen_at,
                            last_seen_at=meta.last_seen_at,
                        )
                    )
                else:
                    existing.last_confidence = meta.confidence
                    existing.last_bounding_box = meta.bounding_box
                    existing.frame_count = meta.frames_seen
                    existing.status = "active"
                    existing.last_seen_at = meta.last_seen_at
            if lost_ids:
                db.execute(
                    update(PersonTrack)
                    .where(
                        PersonTrack.camera_id == camera_id,
                        PersonTrack.session_id == session_id,
                        PersonTrack.track_id.in_(list(lost_ids)),
                    )
                    .values(status="lost")
                )

        return TrackingFrameOutput(
            session_id=session_id,
            tracker_name="bytetrack",
            detection_track_ids=det_track_map,
            active_person_count=active_count,
            unique_person_count=unique_count,
            active_tracks=active_tracks_out,
            should_persist_detection_indices=should_persist_indices,
        )


tracking_manager = CameraTrackingManager()
