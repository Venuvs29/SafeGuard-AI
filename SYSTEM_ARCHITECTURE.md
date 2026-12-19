# System Architecture

## Overview
SafeGuard AI follows a decoupled React SPA + FastAPI REST/WebSocket architecture with SQLAlchemy 2.0 persistence, Alembic schema migrations, and local Ultralytics YOLOv8 + ByteTrack computer vision.

## Layers
1. **Frontend (`src/`)**
   - **Routing & Code Splitting:** React Router v7 with `React.lazy()` + `<Suspense>` per page (`dist/assets/index-*.js` main chunk: ~375 KB).
   - **Auth Layer:** `AuthContext.tsx` + `LoginPage.tsx` (gates routes when backend reports `auth_required: true`, stores short-lived bearer token in `sessionStorage`, never embeds secrets in `VITE_*` vars).
   - **State & API:** `SafetyDataContext.tsx` (live backend data, `localStorage`-persisted UI settings, optimistic rollback on failure, polling error tracking) and `src/services/api.ts` + `src/lib/wsUrl.ts` (cross-origin `http→ws` / `https→wss` conversion + ticketed WS/MJPEG URLs).
   - **Camera UI:** `LiveCameraWorkspace.tsx` (browser webcam or backend USB/RTSP sessions, cleanup on unmount/switch, `ws.onclose` + `fullscreenchange`, live `inferenceFps` interval updates) and `PolygonZoneEditor.tsx`.

2. **Backend Security Middleware (`backend/main.py`, `backend/app/core/`)**
   - `TrustedHostMiddleware` (explicit `ALLOWED_HOSTS`, no `*` in production).
   - Narrow `CORSMiddleware` (`GET/POST/PUT/PATCH/DELETE/OPTIONS`, `Authorization/Content-Type/X-API-Key`, exposes `Content-Disposition`).
   - Process-local sliding-window rate limiter (`rate_limit.py`) returning HTTP `429` + `Retry-After` on auth, camera control/config, event creation, and export routes (exempting `/stream`, WebSockets, `/api/vision/infer`, `/api/health`).
   - Authentication (`security.py`): HS256 JWT + salted `scrypt` password hashing, legacy `X-API-Key` service account, single-use 30s WS/MJPEG tickets (`OneTimeTicketStore`), and central RBAC enforcement (`resolve_required_roles`).
   - Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy` on `/api/*`, `Cache-Control: no-store` on `/api/auth/*`, and `Strict-Transport-Security` over HTTPS (or trusted `X-Forwarded-Proto`).
   - Production startup validator fails fast on unsafe CORS, hosts, missing auth, short secrets, invalid `AUTH_USERS_JSON`, `CAMERA_CREDENTIAL_KEY` without `cryptography`, or `REQUIRE_SHARED_SECURITY_STORE=true` without `REDIS_URL`.

3. **Backend Services (`backend/app/services/`)**
   - `camera_service.py`: SSRF validation (`validate_camera_source`), plain-RTSP IP pinning (`_pin_rtsp_ip`), credential masking (`urlsplit`) + error/log redaction, `source_override` disabled by default, atomic session reservation under lock, OpenCV open/read timeouts, bounded exponential-backoff reconnect, `remove_session()` eviction, injectable `session_factory` for test DB isolation.
   - `vision_service.py` & `tracking_service.py`: Lazy-loaded COCO `yolov8n.pt` + per-camera isolated `BYTETracker`.
   - `ppe_service.py`: Optional custom-trained 2-class PPE detector (`helmet`, `safety_vest`), spatial association, honestly `pending` until weights exist.
   - `zone_monitoring_service.py`: Normalized `[0..1]` ray-casting polygon monitor with self-intersection ("bowtie") rejection, stale-occupant pruning, cooldown cleanup on `reset_zone`.
   - `activity_service.py`: Temporal heuristic detection for `mobile_phone_usage` and `running`; honestly reports `fall_detection`, `fire`, `smoke`, and `machinery` unavailable.
   - `incident_service.py`: Validated idempotent incident + alert creation with rollback safety and partial-unique `src:*` DB enforcement (migration `0007`).
   - `export_service.py`: Formula-safe CSV/XLSX (`sanitize_spreadsheet_cell`) and XML-escaped ReportLab PDF (`escape_pdf_text`) with visible 200-row truncation notices.

4. **Database (`backend/app/models/entities.py`, `backend/alembic/versions/`)**
   - SQLite WAL mode with `PRAGMA foreign_keys=ON` and `PRAGMA busy_timeout=5000` (single-worker pilot).
   - PostgreSQL recommended for multi-user / multi-worker production.
   - Live revision: `0006_add_incident_workflow_fields`. Pending tested migration: `0007_add_fk_and_dedup_constraints`.

## Deployment Topology Note
Built-in rate limits, single-use WS/stream tickets, camera capture sessions, tracking state, and zone occupancy are **process-local (single worker)**. Multi-worker scaling requires PostgreSQL plus Redis/reverse-proxy shared stores.
