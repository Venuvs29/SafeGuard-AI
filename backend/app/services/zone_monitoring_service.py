"""Real-time Safety Zone Monitoring service (Step 4.3).

Uses normalized polygon coordinates [0..1], bottom-center person anchor points,
exact ray-casting + boundary-segment point-in-polygon check, camera/session
isolation, and cooldown-debounced persistence into existing `safety_events`.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Alert, Camera, SafetyEvent, SafetyZonePolygon

_EPS = 1e-9


def polygon_area(points: list[dict[str, float]]) -> float:
    """Compute polygon area using the shoelace formula."""
    n = len(points)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = float(points[i]["x"]), float(points[i]["y"])
        x2, y2 = float(points[(i + 1) % n]["x"]), float(points[(i + 1) % n]["y"])
        total += x1 * y2 - x2 * y1
    return abs(total) * 0.5


def _segments_intersect(
    a: dict[str, float],
    b: dict[str, float],
    c: dict[str, float],
    d: dict[str, float],
) -> bool:
    """Return True if closed line segments ab and cd properly cross or overlap."""
    def _orient(p, q, r) -> float:
        return (q["x"] - p["x"]) * (r["y"] - p["y"]) - (q["y"] - p["y"]) * (r["x"] - p["x"])

    o1, o2 = _orient(a, b, c), _orient(a, b, d)
    o3, o4 = _orient(c, d, a), _orient(c, d, b)
    if (o1 > _EPS and o2 < -_EPS or o1 < -_EPS and o2 > _EPS) and (
        o3 > _EPS and o4 < -_EPS or o3 < -_EPS and o4 > _EPS
    ):
        return True
    if abs(o1) <= _EPS and _point_on_segment(c["x"], c["y"], a["x"], a["y"], b["x"], b["y"]):
        return True
    if abs(o2) <= _EPS and _point_on_segment(d["x"], d["y"], a["x"], a["y"], b["x"], b["y"]):
        return True
    if abs(o3) <= _EPS and _point_on_segment(a["x"], a["y"], c["x"], c["y"], d["x"], d["y"]):
        return True
    if abs(o4) <= _EPS and _point_on_segment(b["x"], b["y"], c["x"], c["y"], d["x"], d["y"]):
        return True
    return False


def is_self_intersecting(points: list[dict[str, float]]) -> bool:
    """Return True if any non-adjacent polygon edges intersect (e.g., bowtie polygon)."""
    n = len(points)
    if n < 4:
        return False
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # Adjacent closing edge
            c, d = points[j], points[(j + 1) % n]
            if _segments_intersect(a, b, c, d):
                return True
    return False


def validate_polygon_points(points: list[dict[str, Any]]) -> list[dict[str, float]]:
    """Validate normalized [0, 1] polygon coordinates (>= 3 finite non-degenerate non-self-intersecting points)."""
    if not isinstance(points, list) or len(points) < 3:
        raise ValueError("Polygon must contain at least 3 valid points.")

    cleaned: list[dict[str, float]] = []
    for idx, pt in enumerate(points):
        if not isinstance(pt, dict) or "x" not in pt or "y" not in pt:
            raise ValueError(f"Point {idx} must include 'x' and 'y' coordinates.")
        try:
            x = float(pt["x"])
            y = float(pt["y"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Point {idx} coordinates must be numeric.") from exc
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError(f"Point {idx} coordinates must be finite numbers.")
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError(f"Point {idx} ({x}, {y}) must be normalized within [0.0, 1.0].")
        cleaned.append({"x": round(x, 6), "y": round(y, 6)})

    if is_self_intersecting(cleaned):
        raise ValueError("Polygon edges must not intersect (avoid self-intersecting shapes).")
    if polygon_area(cleaned) < 1e-5:
        raise ValueError("Polygon area is too small or points are collinear.")
    return cleaned


def _point_on_segment(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    eps: float = _EPS,
) -> bool:
    """Return True if point (px, py) lies directly on segment [(x1, y1), (x2, y2)]."""
    cross = (py - y1) * (x2 - x1) - (px - x1) * (y2 - y1)
    if abs(cross) > eps * max(1.0, abs(x2 - x1) + abs(y2 - y1)):
        return False
    min_x, max_x = min(x1, x2) - eps, max(x1, x2) + eps
    min_y, max_y = min(y1, y2) - eps, max(y1, y2) + eps
    return min_x <= px <= max_x and min_y <= py <= max_y


def point_in_polygon(px: float, py: float, polygon: list[dict[str, float]]) -> bool:
    """Ray-casting point-in-polygon test treating boundary edges/vertices as inside."""
    n = len(polygon)
    if n < 3:
        return False

    # Boundary check first so edge/vertex cases are deterministic
    for i in range(n):
        x1, y1 = float(polygon[i]["x"]), float(polygon[i]["y"])
        x2, y2 = float(polygon[(i + 1) % n]["x"]), float(polygon[(i + 1) % n]["y"])
        if _point_on_segment(px, py, x1, y1, x2, y2):
            return True

    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i]["x"]), float(polygon[i]["y"])
        xj, yj = float(polygon[j]["x"]), float(polygon[j]["y"])
        intersects = ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / ((yj - yi) if abs(yj - yi) > _EPS else _EPS) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def person_bottom_center_normalized(
    bbox: dict[str, float],
    frame_width: int,
    frame_height: int,
) -> tuple[float, float]:
    """Compute normalized [0..1] bottom-center anchor point from person bounding box."""
    fw = max(1.0, float(frame_width))
    fh = max(1.0, float(frame_height))
    x1 = float(bbox["x1"])
    x2 = float(bbox["x2"])
    y2 = float(bbox["y2"])
    nx = (x1 + x2) / 2.0 / fw
    ny = y2 / fh
    return round(max(0.0, min(1.0, nx)), 6), round(max(0.0, min(1.0, ny)), 6)


@dataclass
class ZoneOccupant:
    track_id: int
    bottom_center: dict[str, float]
    entered_at: datetime
    last_seen_at: datetime


class SafetyZoneMonitor:
    """Thread-safe per-camera, per-tracking-session occupancy & debounced event generator."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # camera_id -> current tracking session_id
        self._camera_sessions: dict[int, str | None] = {}
        # (camera_id, safety_zone_id) -> track_id -> ZoneOccupant
        self._occupants: dict[tuple[int, int], dict[int, ZoneOccupant]] = {}
        # (camera_id, safety_zone_id, track_id, event_type) -> last monotonic emit time
        self._cooldowns: dict[tuple[int, int, int, str], float] = {}

    def reset_camera(self, camera_id: int) -> None:
        """Clear occupancy and session tracking state for a camera (stop/restart/reset)."""
        with self._lock:
            self._camera_sessions.pop(camera_id, None)
            keys = [k for k in self._occupants if k[0] == camera_id]
            for k in keys:
                del self._occupants[k]
            cd_keys = [k for k in self._cooldowns if k[0] == camera_id]
            for k in cd_keys:
                del self._cooldowns[k]

    def reset_zone(self, camera_id: int, safety_zone_id: int) -> None:
        with self._lock:
            self._occupants.pop((camera_id, safety_zone_id), None)
            cd_keys = [k for k in self._cooldowns if k[0] == camera_id and k[1] == safety_zone_id]
            for k in cd_keys:
                del self._cooldowns[k]

    def get_zone_occupants(self, camera_id: int, safety_zone_id: int) -> list[dict[str, Any]]:
        with self._lock:
            occ = self._occupants.get((camera_id, safety_zone_id), {})
            return [
                {
                    "track_id": item.track_id,
                    "bottom_center": item.bottom_center,
                    "entered_at": item.entered_at.isoformat(),
                    "last_seen_at": item.last_seen_at.isoformat(),
                }
                for item in sorted(occ.values(), key=lambda o: o.track_id)
            ]

    def get_camera_occupancy_summary(self, camera_id: int) -> dict[int, list[dict[str, Any]]]:
        with self._lock:
            out: dict[int, list[dict[str, Any]]] = {}
            for (cid, szid), occ in self._occupants.items():
                if cid == camera_id:
                    out[szid] = [
                        {
                            "track_id": item.track_id,
                            "bottom_center": item.bottom_center,
                            "entered_at": item.entered_at.isoformat(),
                            "last_seen_at": item.last_seen_at.isoformat(),
                        }
                        for item in sorted(occ.values(), key=lambda o: o.track_id)
                    ]
            return out

    def _can_emit(self, key: tuple[int, int, int, str], cooldown_s: float, mono_now: float) -> bool:
        last = self._cooldowns.get(key)
        if last is not None and (mono_now - last) < cooldown_s:
            return False
        self._cooldowns[key] = mono_now
        return True

    def evaluate_frame(
        self,
        db: Session,
        camera: Camera,
        session_id: str | None,
        active_tracks: list[dict[str, Any]],
        frame_width: int,
        frame_height: int,
        now: datetime | None = None,
        cooldown_seconds: float | None = None,
    ) -> tuple[list[dict[str, Any]], dict[int, list[int]], list[dict[str, Any]]]:
        """Evaluate tracked persons against active polygon zones for THIS camera only.

        Returns:
            (active_zone_payloads, inside_track_ids_by_zone, emitted_events)
        """
        ts = now or datetime.now(timezone.utc)
        mono_now = time.monotonic()
        cooldown = (
            get_settings().zone_event_cooldown_seconds
            if cooldown_seconds is None
            else float(cooldown_seconds)
        )

        # Fetch active safety zones belonging strictly to this camera
        zones = db.scalars(
            select(SafetyZonePolygon).where(
                SafetyZonePolygon.camera_id == camera.id,
                SafetyZonePolygon.active.is_(True),
            )
        ).all()

        zone_payloads = [
            {
                "id": z.id,
                "name": z.name,
                "zone_type": z.zone_type,
                "severity": z.severity,
                "polygon_points": z.polygon_points,
                "active": z.active,
            }
            for z in zones
        ]

        # Track IDs & normalized bottom-centers for current frame (real detections only)
        frame_persons: dict[int, tuple[float, float]] = {}
        for tr in active_tracks:
            tid = tr.get("track_id")
            bbox = tr.get("bounding_box")
            if tid is None or not bbox:
                continue
            frame_persons[int(tid)] = person_bottom_center_normalized(
                bbox, frame_width, frame_height
            )

        emitted_events: list[dict[str, Any]] = []
        inside_by_zone: dict[int, list[int]] = {}
        events_to_persist: list[tuple[SafetyZonePolygon, int, str, str, dict[str, Any]]] = []

        with self._lock:
            # Session isolation: if camera's tracking session changed, wipe stale occupancy
            prev_session = self._camera_sessions.get(camera.id)
            if session_id is not None and prev_session is not None and prev_session != session_id:
                keys = [k for k in self._occupants if k[0] == camera.id]
                for k in keys:
                    del self._occupants[k]
                cd_keys = [k for k in self._cooldowns if k[0] == camera.id]
                for k in cd_keys:
                    del self._cooldowns[k]
            self._camera_sessions[camera.id] = session_id

            for z in zones:
                zkey = (camera.id, z.id)
                occ = self._occupants.setdefault(zkey, {})
                current_inside: set[int] = set()

                for tid, (nx, ny) in frame_persons.items():
                    if point_in_polygon(nx, ny, z.polygon_points):
                        current_inside.add(tid)
                        if tid not in occ:
                            # NEW ENTRY
                            occ[tid] = ZoneOccupant(
                                track_id=tid,
                                bottom_center={"x": nx, "y": ny},
                                entered_at=ts,
                                last_seen_at=ts,
                            )
                            event_type = f"{z.zone_type}_zone_entry"
                            desc = (
                                f"Tracked person (Track ID #{tid}) entered "
                                f"{z.zone_type} zone '{z.name}' on {camera.camera_code}."
                            )
                            cd_key = (camera.id, z.id, tid, event_type)
                            if self._can_emit(cd_key, cooldown, mono_now):
                                meta = {
                                    "event_type": event_type,
                                    "safety_zone_name": z.name,
                                    "zone_type": z.zone_type,
                                    "bottom_center": {"x": nx, "y": ny},
                                    "session_id": session_id,
                                    "frame_size": {"width": frame_width, "height": frame_height},
                                }
                                events_to_persist.append((z, tid, event_type, desc, meta))
                        else:
                            # Still inside — update last seen only (no duplicate entry event!)
                            occ[tid].bottom_center = {"x": nx, "y": ny}
                            occ[tid].last_seen_at = ts

                # Handle EXITS: track was inside and is now observed OUTSIDE in this frame
                exited_ids = [tid for tid in list(occ.keys()) if tid in frame_persons and tid not in current_inside]
                for tid in exited_ids:
                    nx, ny = frame_persons[tid]
                    del occ[tid]
                    if z.zone_type == "restricted":
                        event_type = "restricted_zone_exit"
                        desc = (
                            f"Tracked person (Track ID #{tid}) exited "
                            f"restricted zone '{z.name}' on {camera.camera_code}."
                        )
                        cd_key = (camera.id, z.id, tid, event_type)
                        if self._can_emit(cd_key, cooldown, mono_now):
                            meta = {
                                "event_type": event_type,
                                "safety_zone_name": z.name,
                                "zone_type": z.zone_type,
                                "bottom_center": {"x": nx, "y": ny},
                                "session_id": session_id,
                                "frame_size": {"width": frame_width, "height": frame_height},
                            }
                            events_to_persist.append((z, tid, event_type, desc, meta))

                # Prune stale occupants no longer seen in frames (prevents phantom counts)
                stale_after_s = max(cooldown, 15.0)
                stale_ids = [
                    tid
                    for tid, item in occ.items()
                    if tid not in frame_persons and (ts - item.last_seen_at).total_seconds() > stale_after_s
                ]
                for tid in stale_ids:
                    del occ[tid]

                inside_by_zone[z.id] = sorted(current_inside)

            # Prune expired cooldown entries to prevent unbounded memory growth
            if len(self._cooldowns) > 2048:
                cd_expired = [k for k, t in self._cooldowns.items() if (mono_now - t) > max(cooldown * 2, 60.0)]
                for k in cd_expired:
                    del self._cooldowns[k]

        # Persist real SafetyEvent rows in SQLite (worker_id ALWAYS None here!)
        for z, tid, event_type, desc, meta in events_to_persist:
            ev_severity = "warning" if event_type.endswith("_exit") else z.severity
            ev = SafetyEvent(
                worker_id=None,  # No invented worker identity
                camera_id=camera.id,
                department_id=z.department_id,
                zone_id=z.location_zone_id or camera.zone_id,
                safety_zone_id=z.id,
                track_id=tid,
                title=f"{z.zone_type.title()} Zone {'Exit' if event_type.endswith('_exit') else 'Entry'}: {z.name}",
                category="safety_zone",
                dedup_key=f"cam:{camera.id}|sz:{z.id}|trk:{tid}|type:{event_type}",
                violation_type=event_type,
                severity=ev_severity,
                description=desc,
                status="open",
                source_type="safety_zone_monitor",
                event_metadata=meta,
                status_history=[
                    {"status": "open", "at": ts.isoformat(), "note": "Created by safety_zone_monitor"}
                ],
                created_at=ts,
            )
            db.add(ev)
            db.flush()

            if event_type.endswith("_entry"):
                db.add(
                    Alert(
                        event_id=ev.id,
                        title=ev.title,
                        message=desc,
                        alert_type=ev_severity,
                        is_read=False,
                        acknowledged=False,
                        created_at=ts,
                    )
                )

            emitted_events.append(
                {
                    "event_id": ev.id,
                    "safety_zone_id": z.id,
                    "safety_zone_name": z.name,
                    "zone_type": z.zone_type,
                    "camera_id": camera.id,
                    "camera_code": camera.camera_code,
                    "track_id": tid,
                    "event_type": event_type,
                    "severity": ev_severity,
                    "description": desc,
                    "created_at": ts.isoformat(),
                    "metadata": meta,
                }
            )

        return zone_payloads, inside_by_zone, emitted_events


zone_monitor = SafetyZoneMonitor()
