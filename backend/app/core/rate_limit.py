"""Process-local sliding-window rate limiter for sensitive API endpoints (Batch 2).

NOTE: This limiter stores counters in process memory (single-worker / single-instance).
For horizontally scaled or multi-worker production deployments, enforce equivalent
distributed limits at the reverse proxy (Nginx / Caddy / Cloudflare) or Redis.
"""
from __future__ import annotations

import threading
import time
from collections import deque

from app.core.config import Settings, get_settings


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def check(self, bucket: str, client_key: str, limit: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        """Record a request and return `(allowed, retry_after_seconds)`."""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)
        with self._lock:
            dq = self._hits.get(key)
            if dq is None:
                dq = deque()
                self._hits[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            # Opportunistic cleanup so idle keys don't accumulate forever
            if len(self._hits) > 4096:
                stale = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                for k in stale:
                    del self._hits[k]
        return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def resolve_rate_limit_rule(method: str, path: str, settings: Settings | None = None) -> tuple[str, int] | None:
    """Return `(bucket_name, max_requests_per_minute)` for sensitive endpoints, or None."""
    cfg = settings or get_settings()
    if not cfg.rate_limit_enabled:
        return None
    m = method.upper()
    if m == "OPTIONS":
        return None

    # Auth endpoints
    if path in {"/api/auth/login", "/api/auth/ws-ticket"} and m == "POST":
        return "auth", cfg.rate_limit_auth_per_minute

    # Export endpoints
    if path == "/api/analytics/export" and m == "GET":
        return "export", cfg.rate_limit_export_per_minute

    # Incident / event creation
    if path == "/api/events" and m == "POST":
        return "incident_create", cfg.rate_limit_incident_create_per_minute

    # Camera control (start / stop / tracking reset)
    if m == "POST" and path.startswith("/api/cameras/"):
        if path.endswith("/start") or path.endswith("/stop") or path.endswith("/tracking/reset"):
            return "camera_control", cfg.rate_limit_camera_control_per_minute

    # Camera configuration (create / update / delete)
    if m in {"POST", "PUT", "DELETE"} and (path == "/api/cameras" or path.startswith("/api/cameras/")):
        if not (path.endswith("/start") or path.endswith("/stop") or path.endswith("/tracking/reset")):
            return "camera_config", cfg.rate_limit_camera_config_per_minute

    # Explicitly do NOT limit MJPEG streaming, WebSockets, frame inference uploads, or /api/health
    return None
