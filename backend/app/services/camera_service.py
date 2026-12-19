"""Backend OpenCV camera session manager & credential sanitizer (Step 3).

Supports USB camera indices (e.g., '0', 'usb://0') and RTSP URLs kept strictly
server-side. Never exposes RTSP credentials to the frontend. Never saves raw
frames to disk by default.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

from fastapi import WebSocket
from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import is_encrypted_value, unprotect_camera_source
from app.database.session import SessionLocal
from app.models.entities import Camera, Detection
from app.services.activity_service import activity_service
from app.services.incident_service import incident_service
from app.services.ppe_service import associate_ppe_with_persons, ppe_service
from app.services.tracking_service import tracking_manager
from app.services.vision_service import vision_service
from app.services.zone_monitoring_service import zone_monitor

logger = logging.getLogger("worker_safety_ai.camera")

_EMBEDDED_URL_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>]+)")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "100.100.100.200",
        "metadata.google.internal",
        "metadata.goog",
        "metadata",
    }
)
_MAX_USB_INDEX = 15


def sanitize_camera_source(source: str) -> str:
    """Mask embedded credentials in any URL scheme (handles '@' in passwords and username-only URLs)."""
    raw = (source or "").strip()
    if not raw:
        return ""
    if is_encrypted_value(raw):
        return "rtsp://***:***@<encrypted>"
    try:
        parts = urlsplit(raw)
    except Exception:
        return "<invalid-source>"
    if not parts.scheme or parts.username is None and parts.password is None:
        return raw
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError:
        port = None
    netloc = f"***:***@{host}:{port}" if port is not None else f"***:***@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def redact_credentials_in_text(text: str) -> str:
    """Redact credentials inside any URLs embedded in error messages or logs."""
    if not text:
        return ""
    return _EMBEDDED_URL_RE.sub(lambda m: sanitize_camera_source(m.group(1)), text)


def _is_host_allowlisted(hostname: str, ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None, entries: list[str]) -> bool:
    host_lower = hostname.strip().lower().rstrip(".")
    for raw in entries:
        entry = raw.strip().lower().rstrip(".")
        if not entry:
            continue
        if "/" in entry:
            try:
                net = ipaddress.ip_network(entry, strict=False)
                if ip_obj is not None and ip_obj in net:
                    return True
            except ValueError:
                continue
        else:
            try:
                allowed_ip = ipaddress.ip_address(entry)
                if ip_obj is not None and ip_obj == allowed_ip:
                    return True
            except ValueError:
                if host_lower == entry:
                    return True
    return False


def _validate_resolved_ip(
    hostname: str,
    ip_str: str,
    *,
    allow_private: bool,
    allowlist: list[str],
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise ValueError(f"Camera host '{hostname}' resolved to an invalid IP address.") from exc

    # Unconditionally block cloud metadata IPs
    if ip_str in _BLOCKED_METADATA_HOSTS:
        raise ValueError("Camera destination targets a blocked metadata endpoint.")

    if ip_obj.is_loopback or ip_obj.is_unspecified or ip_obj.is_multicast:
        raise ValueError(f"Camera destination IP '{ip_str}' is blocked (loopback/unspecified/multicast).")

    if ip_obj.is_link_local:
        raise ValueError(f"Camera destination IP '{ip_str}' is blocked (link-local address).")

    if ip_obj.is_reserved:
        raise ValueError(f"Camera destination IP '{ip_str}' is blocked (reserved address).")

    if ip_obj.is_private:
        if _is_host_allowlisted(hostname, ip_obj, allowlist) or allow_private:
            return ip_obj
        raise ValueError(
            f"Private/internal camera host '{hostname}' is not authorized. "
            "Add it to CAMERA_ALLOWED_RTSP_HOSTS to allow factory LAN cameras."
        )

    # Public IP: allow only if allowlist is empty or explicitly matched
    if allowlist and not _is_host_allowlisted(hostname, ip_obj, allowlist):
        raise ValueError(f"Camera host '{hostname}' is not in CAMERA_ALLOWED_RTSP_HOSTS.")
    return ip_obj


def validate_camera_source(
    source: str,
    *,
    allow_placeholder: bool = True,
    allow_browser: bool = True,
    resolve_dns: bool = True,
) -> tuple[str, str, str | None]:
    """Strictly validate a camera source URL/index to prevent SSRF & FFmpeg protocol abuse.

    Returns `(source_type, normalized_source, pinned_ip_or_none)`.
    Never includes raw credentials in raised ValueError messages.
    """
    raw = (source or "").strip()
    if not raw:
        raise ValueError("Camera source cannot be empty.")
    if is_encrypted_value(raw):
        return "rtsp", raw, None
    if _CONTROL_CHAR_RE.search(raw) or any(ch.isspace() for ch in raw):
        raise ValueError("Camera source must not contain whitespace or control characters.")
    if raw.startswith("-"):
        raise ValueError("Camera source must not begin with '-'.")

    lower = raw.lower()

    if lower.isdigit():
        idx = int(lower)
        if idx < 0 or idx > _MAX_USB_INDEX:
            raise ValueError(f"USB camera index must be between 0 and {_MAX_USB_INDEX}.")
        return "usb", str(idx), None

    if lower.startswith("usb://"):
        idx_str = raw[6:]
        if not idx_str.isdigit():
            raise ValueError("USB camera source must be formatted as 'usb://<index>' (digits only).")
        idx = int(idx_str)
        if idx < 0 or idx > _MAX_USB_INDEX:
            raise ValueError(f"USB camera index must be between 0 and {_MAX_USB_INDEX}.")
        return "usb", f"usb://{idx}", None

    if lower == "webcam" or lower.startswith("browser://"):
        if not allow_browser:
            raise ValueError(
                "This camera is configured for Browser Local Webcam capture. "
                "Click 'Start Webcam' in Live Monitoring to stream browser frames to /api/vision/infer."
            )
        return "browser_webcam", raw, None

    if lower.startswith("unconnected://"):
        if not allow_placeholder:
            raise ValueError(
                f"Camera has an unconnected source ('{sanitize_camera_source(raw)}'). "
                "Provide a USB index (e.g., 0) or authorized RTSP URL, or use Browser Local Webcam mode."
            )
        return "unconnected_placeholder", raw, None

    if lower.startswith("rtsp://") or lower.startswith("rtsps://"):
        try:
            parts = urlsplit(raw)
        except Exception as exc:
            raise ValueError("Invalid RTSP URL syntax.") from exc

        scheme = parts.scheme.lower()
        if scheme not in {"rtsp", "rtsps"}:
            raise ValueError("Unsupported RTSP URL scheme.")

        hostname = (parts.hostname or "").strip()
        if not hostname:
            raise ValueError("RTSP URL must include a valid hostname or IP address.")

        try:
            port = parts.port
        except ValueError as exc:
            raise ValueError("RTSP URL contains an invalid port.") from exc
        if port is not None and not (1 <= port <= 65535):
            raise ValueError("RTSP URL port must be between 1 and 65535.")

        host_lower = hostname.lower().rstrip(".")
        if host_lower in {"localhost", "localhost.localdomain"} or host_lower.endswith(".localhost"):
            raise ValueError("Loopback camera host 'localhost' is blocked.")
        if host_lower in _BLOCKED_METADATA_HOSTS:
            raise ValueError("Camera destination targets a blocked metadata endpoint.")

        settings = get_settings()
        allowlist = settings.camera_allowed_rtsp_host_list
        allow_private = settings.camera_allow_private_rtsp

        pinned_ip: str | None = None
        # Direct IP literal check (no DNS needed)
        literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
        try:
            literal_ip = ipaddress.ip_address(host_lower)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            _validate_resolved_ip(host_lower, str(literal_ip), allow_private=allow_private, allowlist=allowlist)
            pinned_ip = str(literal_ip)
        elif resolve_dns:
            try:
                addr_infos = socket.getaddrinfo(hostname, port or (322 if scheme == "rtsps" else 554), type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise ValueError(f"Unable to resolve camera hostname '{hostname}'.") from exc
            resolved_ips = sorted({str(info[4][0]) for info in addr_infos if info and info[4]})
            if not resolved_ips:
                raise ValueError(f"Camera hostname '{hostname}' resolved to no IP addresses.")
            for ip_str in resolved_ips:
                _validate_resolved_ip(hostname, ip_str, allow_private=allow_private, allowlist=allowlist)
            if scheme == "rtsp":
                pinned_ip = resolved_ips[0]
        else:
            # Hostname without DNS resolution: must still be explicitly allowlisted if strict allowlist set
            if allowlist and not _is_host_allowlisted(host_lower, None, allowlist):
                raise ValueError(f"Camera host '{hostname}' is not in CAMERA_ALLOWED_RTSP_HOSTS.")

        return "rtsp", raw, pinned_ip

    raise ValueError(
        "Unsupported camera source scheme. Allowed: rtsp://, rtsps://, usb://<index>, numeric USB index, or browser://."
    )


def _pin_rtsp_ip(source: str, pinned_ip: str) -> str:
    """Rewrite plain rtsp:// hostname to its already-validated IP to prevent DNS rebinding."""
    parts = urlsplit(source)
    if parts.scheme.lower() != "rtsp":
        return source
    ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
    userinfo = ""
    if parts.username is not None:
        userinfo = parts.username
        if parts.password is not None:
            userinfo += f":{parts.password}"
        userinfo += "@"
    port_suffix = f":{parts.port}" if parts.port is not None else ""
    return urlunsplit((parts.scheme, f"{userinfo}{ip_host}{port_suffix}", parts.path, parts.query, parts.fragment))


def classify_source_type(source: str) -> str:
    if is_encrypted_value(source):
        return "rtsp"
    s = (source or "").strip().lower()
    if s.startswith("rtsp://") or s.startswith("rtsps://"):
        return "rtsp"
    if s.startswith("usb://") or s.isdigit():
        return "usb"
    if s.startswith("browser://") or s == "webcam":
        return "browser_webcam"
    return "unconnected_placeholder"


def _parse_opencv_source(source: str) -> int | str:
    s = (source or "").strip()
    if s.isdigit():
        return int(s)
    if s.lower().startswith("usb://"):
        idx = s[6:].strip()
        if idx.isdigit():
            return int(idx)
    return s


class CameraWsHub:
    """Per-camera WebSocket broadcast manager so detections never mix across cameras."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: dict[int, set[WebSocket]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, camera_id: int, ws: WebSocket) -> None:
        await ws.accept()
        with self._lock:
            self._clients.setdefault(camera_id, set()).add(ws)

    def disconnect(self, camera_id: int, ws: WebSocket) -> None:
        with self._lock:
            conns = self._clients.get(camera_id)
            if conns:
                conns.discard(ws)
                if not conns:
                    del self._clients[camera_id]

    async def broadcast(self, camera_id: int, payload: dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._clients.get(camera_id, set()))
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(camera_id, ws)

    def broadcast_from_thread(self, camera_id: int, payload: dict[str, Any]) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(camera_id, payload), self._loop)


ws_hub = CameraWsHub()


@dataclass
class CameraSession:
    camera_id: int
    camera_code: str
    source: str
    source_type: str
    width: int
    height: int
    target_fps: float
    run_inference: bool
    active: bool = False
    connection_status: str = "disconnected"
    inference_status: str = "idle"
    last_worker_count: int = 0
    last_detection_count: int = 0
    last_processing_time_ms: float = 0.0
    last_frame_at: datetime | None = None
    last_error: str | None = None
    latest_jpeg: bytes | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    frame_lock: threading.Lock = field(default_factory=threading.Lock)

    def to_status_dict(self) -> dict[str, Any]:
        info = vision_service.get_model_info(load_if_needed=False)
        trk = tracking_manager.get_summary(self.camera_id)
        return {
            "camera_id": self.camera_id,
            "camera_code": self.camera_code,
            "active": self.active,
            "connection_status": self.connection_status,
            "inference_status": self.inference_status,
            "source_type": self.source_type,
            "source_masked": sanitize_camera_source(self.source),
            "target_fps": self.target_fps,
            "frame_width": self.width,
            "frame_height": self.height,
            "last_worker_count": self.last_worker_count,
            "last_detection_count": self.last_detection_count,
            "last_unique_person_count": trk["unique_person_count"],
            "active_track_count": trk["active_track_count"],
            "tracker_name": trk["tracker_name"],
            "tracking_session_id": trk["session_id"],
            "last_processing_time_ms": self.last_processing_time_ms,
            "last_frame_at": self.last_frame_at,
            "last_error": self.last_error,
            "unsupported_classes": info["unsupported_target_classes"],
        }


class CameraSessionManager:
    def __init__(self, session_factory: Callable[[], Session] | None = None) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[int, CameraSession] = {}
        self._session_factory = session_factory

    def set_session_factory(self, session_factory: Callable[[], Session] | None) -> None:
        """Override the SQLAlchemy session factory (used for test isolation)."""
        with self._lock:
            self._session_factory = session_factory

    def _open_session(self) -> Session:
        with self._lock:
            factory = self._session_factory
        return factory() if factory is not None else SessionLocal()

    def get_status(self, camera_id: int, camera_code: str = "", camera_source: str = "") -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(camera_id)
            if session:
                return session.to_status_dict()
        info = vision_service.get_model_info(load_if_needed=False)
        trk = tracking_manager.get_summary(camera_id)
        return {
            "camera_id": camera_id,
            "camera_code": camera_code,
            "active": False,
            "connection_status": "disconnected",
            "inference_status": "idle",
            "source_type": classify_source_type(camera_source),
            "source_masked": sanitize_camera_source(camera_source),
            "target_fps": get_settings().inference_fps,
            "frame_width": get_settings().camera_capture_width,
            "frame_height": get_settings().camera_capture_height,
            "last_worker_count": 0,
            "last_detection_count": 0,
            "last_unique_person_count": trk["unique_person_count"],
            "active_track_count": trk["active_track_count"],
            "tracker_name": trk["tracker_name"],
            "tracking_session_id": trk["session_id"],
            "last_processing_time_ms": 0.0,
            "last_frame_at": None,
            "last_error": None,
            "unsupported_classes": info["unsupported_target_classes"],
        }

    def start_session(
        self,
        camera: Camera,
        source_override: str | None = None,
        width: int | None = None,
        height: int | None = None,
        inference_fps: float | None = None,
        run_inference: bool = True,
    ) -> dict[str, Any]:
        settings = get_settings()
        if source_override is not None and source_override.strip():
            if not settings.camera_allow_source_override:
                raise ValueError(
                    "source_override is disabled. Set CAMERA_ALLOW_SOURCE_OVERRIDE=true only for explicitly authorized deployments."
                )
            candidate_raw = source_override.strip()
        else:
            candidate_raw = unprotect_camera_source((camera.camera_source or "").strip())

        src_type, validated_source, pinned_ip = validate_camera_source(
            candidate_raw,
            allow_placeholder=False,
            allow_browser=False,
            resolve_dns=True,
        )

        # Pin plain rtsp:// to validated IP to prevent DNS rebinding before OpenCV connects
        connect_source = _pin_rtsp_ip(validated_source, pinned_ip) if (src_type == "rtsp" and pinned_ip) else validated_source

        session = CameraSession(
            camera_id=camera.id,
            camera_code=camera.camera_code,
            source=connect_source,
            source_type=src_type,
            width=width or settings.camera_capture_width,
            height=height or settings.camera_capture_height,
            target_fps=inference_fps or settings.inference_fps,
            run_inference=run_inference,
            active=True,
            connection_status="connecting",
            inference_status="starting" if run_inference else "disabled",
        )

        # Atomic check-and-reserve under _lock to prevent concurrent start races
        with self._lock:
            existing = self._sessions.get(camera.id)
            if existing and existing.active:
                raise RuntimeError(f"Camera {camera.camera_code} already has an active capture session.")
            self._sessions[camera.id] = session

        try:
            # Ensure fresh ByteTrack + zone + activity + PPE state when starting a new camera session
            with self._open_session() as db:
                tracking_manager.reset_camera(camera.id, db=db)
            zone_monitor.reset_camera(camera.id)
            activity_service.reset_camera(camera.id)
            ppe_service.reset_camera(camera.id)

            thread = threading.Thread(
                target=self._capture_loop,
                args=(session,),
                daemon=True,
                name=f"camera-session-{camera.id}",
            )
            session.thread = thread
            thread.start()
        except Exception:
            session.active = False
            with self._lock:
                if self._sessions.get(camera.id) is session:
                    del self._sessions[camera.id]
            raise
        return session.to_status_dict()

    def remove_session(self, camera_id: int) -> None:
        """Stop and evict a deleted camera's session entry to prevent unbounded memory growth."""
        self.stop_session(camera_id)
        with self._lock:
            self._sessions.pop(camera_id, None)

    def stop_session(self, camera_id: int) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(camera_id)
        if not session:
            with self._open_session() as db:
                tracking_manager.reset_camera(camera_id, db=db)
            zone_monitor.reset_camera(camera_id)
            activity_service.reset_camera(camera_id)
            ppe_service.reset_camera(camera_id)
            return self.get_status(camera_id)
        session.stop_event.set()
        if session.thread and session.thread.is_alive():
            session.thread.join(timeout=3.0)
        session.active = False
        session.connection_status = "disconnected"
        session.inference_status = "stopped"
        with session.frame_lock:
            session.latest_jpeg = None
        with self._open_session() as db:
            tracking_manager.reset_camera(camera_id, db=db)
        zone_monitor.reset_camera(camera_id)
        activity_service.reset_camera(camera_id)
        ppe_service.reset_camera(camera_id)
        ws_hub.broadcast_from_thread(
            camera_id,
            {"type": "session_status", "data": self._json_safe_status(session.to_status_dict())},
        )
        return session.to_status_dict()

    def stop_all(self) -> None:
        with self._lock:
            ids = list(self._sessions.keys())
        for cam_id in ids:
            self.stop_session(cam_id)

    def get_latest_jpeg(self, camera_id: int) -> bytes | None:
        with self._lock:
            session = self._sessions.get(camera_id)
        if not session or not session.active:
            return None
        with session.frame_lock:
            return session.latest_jpeg

    def _json_safe_status(self, data: dict[str, Any]) -> dict[str, Any]:
        out = dict(data)
        if isinstance(out.get("last_frame_at"), datetime):
            out["last_frame_at"] = out["last_frame_at"].isoformat()
        return out

    def _capture_loop(self, session: CameraSession) -> None:
        cap = None
        try:
            import cv2

            cv_source = _parse_opencv_source(session.source)
            cap = cv2.VideoCapture(cv_source)
            if cap is not None:
                # Apply bounded open/read timeouts when supported by OpenCV backend
                for prop_name, timeout_ms in (
                    ("CAP_PROP_OPEN_TIMEOUT_MSEC", 5000),
                    ("CAP_PROP_READ_TIMEOUT_MSEC", 5000),
                ):
                    prop_id = getattr(cv2, prop_name, None)
                    if prop_id is not None:
                        try:
                            cap.set(prop_id, timeout_ms)
                        except Exception:
                            pass
            if not cap or not cap.isOpened():
                session.active = False
                session.connection_status = "error"
                session.inference_status = "stopped"
                session.last_error = f"Unable to open video source ({sanitize_camera_source(session.source)})."
                ws_hub.broadcast_from_thread(
                    session.camera_id,
                    {"type": "session_status", "data": self._json_safe_status(session.to_status_dict())},
                )
                return

            cap.set(cv2.CAP_PROP_FRAME_WIDTH, session.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, session.height)
            session.connection_status = "connected"
            session.inference_status = "running" if session.run_inference else "disabled"
            ws_hub.broadcast_from_thread(
                session.camera_id,
                {"type": "session_status", "data": self._json_safe_status(session.to_status_dict())},
            )

            interval = 1.0 / max(0.2, session.target_fps)
            consecutive_failures = 0
            max_reconnect_attempts = 3
            frame_counter = 0
            while not session.stop_event.is_set():
                loop_start = time.perf_counter()
                ok, frame = cap.read()
                if not ok or frame is None:
                    consecutive_failures += 1
                    if consecutive_failures > max_reconnect_attempts or session.stop_event.is_set():
                        session.connection_status = "disconnected"
                        session.last_error = "Camera frame read failed or device disconnected."
                        break
                    backoff = 0.5 * (2 ** (consecutive_failures - 1))
                    session.connection_status = "reconnecting"
                    session.last_error = f"Transient read failure; retrying ({consecutive_failures}/{max_reconnect_attempts})."
                    ws_hub.broadcast_from_thread(
                        session.camera_id,
                        {"type": "session_status", "data": self._json_safe_status(session.to_status_dict())},
                    )
                    if session.stop_event.wait(backoff):
                        break
                    try:
                        cap.release()
                    except Exception:
                        pass
                    cap = cv2.VideoCapture(cv_source)
                    if cap and cap.isOpened():
                        cap.set(cv2.CAP_PROP_FRAME_WIDTH, session.width)
                        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, session.height)
                        session.connection_status = "connected"
                        session.last_error = None
                    continue
                consecutive_failures = 0

                # Encode preview JPEG strictly in memory (never written to disk)
                enc_ok, jpeg_buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                if enc_ok:
                    with session.frame_lock:
                        session.latest_jpeg = jpeg_buf.tobytes()

                now = datetime.now(timezone.utc)
                session.last_frame_at = now

                if session.run_inference:
                    try:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        pil_img = Image.fromarray(rgb)
                        raw_dets, w, h, elapsed_ms = vision_service.infer_pil_image(pil_img)
                        use_tracking = get_settings().tracking_enabled
                        frame_counter += 1
                        ppe_info = ppe_service.get_model_info(load_if_needed=False)
                        ppe_status = ppe_info["status"]
                        ppe_detections_out: list[dict[str, Any]] = []
                        person_compliance_out: list[dict[str, Any]] = []
                        response_items = []
                        with self._open_session() as db:
                            if session.stop_event.is_set():
                                break
                            track_out = (
                                tracking_manager.update(session.camera_id, raw_dets, now=now, db=db)
                                if use_tracking
                                else None
                            )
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
                                    True
                                    if not track_out
                                    else (idx in track_out.should_persist_detection_indices)
                                )
                                det_id = None
                                if should_persist:
                                    row = Detection(
                                        camera_id=session.camera_id,
                                        worker_id=None,  # Tracking IDs are NOT registered workers
                                        track_id=tid,
                                        class_name=d.class_name,
                                        confidence=d.confidence,
                                        bounding_box=bbox,
                                        detected_at=now,
                                    )
                                    db.add(row)
                                    db.flush()
                                    det_id = row.id
                                response_items.append(
                                    {
                                        "detection_id": det_id,
                                        "track_id": tid,
                                        "class_name": d.class_name,
                                        "confidence": d.confidence,
                                        "bounding_box": bbox,
                                        "detected_at": now.isoformat(),
                                    }
                                )
                            cam_row = db.get(Camera, session.camera_id)
                            zone_payloads, inside_by_zone, zone_events_out = (
                                zone_monitor.evaluate_frame(
                                    db=db,
                                    camera=cam_row,
                                    session_id=track_out.session_id if track_out else None,
                                    active_tracks=track_out.active_tracks if track_out else [],
                                    frame_width=w,
                                    frame_height=h,
                                    now=now,
                                )
                                if cam_row is not None
                                else ([], {}, [])
                            )
                            activity_out = (
                                activity_service.evaluate_frame(
                                    db=db,
                                    camera=cam_row,
                                    session_id=track_out.session_id if track_out else None,
                                    raw_detections=raw_dets,
                                    active_tracks=track_out.active_tracks if track_out else [],
                                    now=now,
                                )
                                if cam_row is not None
                                else []
                            )
                            # Real-time 4-PPE inference ONLY when custom PPE weights are genuinely loaded
                            every_n = max(1, get_settings().ppe_inference_every_n_frames)
                            if (
                                cam_row is not None
                                and ppe_status == "loaded"
                                and (frame_counter % every_n == 0)
                            ):
                                try:
                                    raw_ppe, _pw, _ph, _pms = ppe_service.infer_pil_image(pil_img)
                                    assoc, comp = associate_ppe_with_persons(
                                        raw_ppe,
                                        track_out.active_tracks if track_out else [],
                                        ppe_info.get("supported_ppe_items") or ppe_info["supported_ppe_classes"],
                                        supported_model_classes=ppe_info.get("supported_model_classes"),
                                        frame_width=w,
                                        frame_height=h,
                                        camera_id=cam_row.id,
                                        timestamp=now.isoformat(),
                                    )
                                    comp = ppe_service.smoother.update(cam_row.id, comp)
                                    ppe_service.persist_results(
                                        db,
                                        cam_row.id,
                                        track_out.session_id if track_out else None,
                                        assoc,
                                        comp,
                                        now=now,
                                    )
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
                                            "camera_id": cam_row.id,
                                            "timestamp": now.isoformat(),
                                            "notes": c.notes,
                                        }
                                        for c in comp
                                    ]
                                except Exception as ppe_exc:
                                    ppe_status = "unavailable"
                                    logger.warning(
                                        "PPE inference skipped on camera %s: %s",
                                        session.camera_code,
                                        redact_credentials_in_text(str(ppe_exc)),
                                    )
                            db.commit()
                            if cam_row is not None:
                                for act in activity_out:
                                    if act.get("verification_status") == "detected":
                                        incident_service.create_from_activity(db, cam_row, act)
                                if ppe_status == "loaded":
                                    for comp_item in person_compliance_out:
                                        incident_service.create_from_ppe_compliance(db, cam_row, ppe_status, comp_item)

                        worker_count = sum(1 for d in raw_dets if d.class_name.lower() == "person")
                        session.last_worker_count = worker_count
                        session.last_detection_count = len(response_items)
                        session.last_processing_time_ms = elapsed_ms
                        session.inference_status = "running"

                        info = vision_service.get_model_info(load_if_needed=False)
                        ws_hub.broadcast_from_thread(
                            session.camera_id,
                            {
                                "type": "inference",
                                "data": {
                                    "camera_id": session.camera_id,
                                    "camera_code": session.camera_code,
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
                                    "ppe_status": ppe_status,
                                    "ppe_model_name": ppe_info["model_path"],
                                    "ppe_detections": ppe_detections_out,
                                    "person_ppe_compliance": person_compliance_out,
                                    "safety_zones": zone_payloads,
                                    "zone_occupants": {str(k): v for k, v in inside_by_zone.items()},
                                    "zone_events": zone_events_out,
                                    "activity_detections": activity_out,
                                    "detections": response_items,
                                    "frame_width": w,
                                    "frame_height": h,
                                    "frame_timestamp": now.isoformat(),
                                    "processing_time_ms": elapsed_ms,
                                    "supported_classes": info["supported_target_classes"],
                                    "unsupported_classes": info["unsupported_target_classes"],
                                },
                            },
                        )
                    except Exception as exc:
                        safe_err = redact_credentials_in_text(f"Inference error: {exc}")
                        session.inference_status = "error"
                        session.last_error = safe_err
                        logger.warning("Inference error on camera %s: %s", session.camera_code, safe_err)

                remaining = interval - (time.perf_counter() - loop_start)
                if remaining > 0:
                    session.stop_event.wait(remaining)
        except Exception as exc:
            safe_err = redact_credentials_in_text(f"{type(exc).__name__}: {exc}")
            session.connection_status = "error"
            session.inference_status = "error"
            session.last_error = safe_err
            logger.error("Capture loop failed on camera %s: %s", session.camera_code, safe_err)
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            session.active = False
            if session.connection_status == "connected":
                session.connection_status = "disconnected"
            ws_hub.broadcast_from_thread(
                session.camera_id,
                {"type": "session_status", "data": self._json_safe_status(session.to_status_dict())},
            )


camera_manager = CameraSessionManager()
