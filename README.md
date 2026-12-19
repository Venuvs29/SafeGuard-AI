# SafeGuard AI — Worker Safety Monitoring System

A full-stack industrial safety monitoring, computer-vision analytics, and incident-management platform built with React 19, TypeScript, FastAPI, SQLAlchemy 2.0, SQLite (WAL mode), Ultralytics YOLOv8, and ByteTrack.

> **Status:** Batches 1, 2, 2.1, and 3 implemented and verified locally (`pytest` suite includes endpoint-by-endpoint RBAC audit, `npm test`: 3 unit tests, `vite build`: warning-free). **Not yet deployed publicly.** Live `backend/worker_safety.db` remains at Alembic revision `0006_add_incident_workflow_fields` (migration `0007_add_fk_and_dedup_constraints` is ready and tested on temporary databases, awaiting explicit operator approval).

## Tech Stack
- **Frontend:** React 19, TypeScript, Vite 6 (route-level code splitting), Tailwind CSS v4, shadcn/ui, React Router, Recharts, Lucide React
- **Backend:** Python 3.13 (3.11+ supported), FastAPI, SQLAlchemy 2.0, SQLite (WAL mode), Alembic, Pydantic v2
- **Security:** HS256 JWT tokens, salted `scrypt` password hashing, RBAC (`admin` / `operator` / `viewer`), single-use 30s WebSocket & MJPEG tickets, SSRF/RTSP URL validation & IP pinning, optional Fernet encryption at rest (`cryptography`), CSV/XLSX formula sanitization, ReportLab XML escaping, `TrustedHostMiddleware`, narrow CORS, CSP/HSTS/security headers, process-local sliding-window rate limiting
- **Computer Vision & AI:** Ultralytics YOLOv8 (`yolov8n.pt`, CPU PyTorch), ByteTrack (`lap`), OpenCV, Pillow
- **Exports:** `openpyxl` (`.xlsx`), `reportlab` (`.pdf`), Python `csv` (UTF-8 BOM)

## Implemented Routes (10 Pages + Login Gate)
| Route | Module | Notes |
|---|---|---|
| `/` | Dashboard | Live database-backed KPIs, real 30-day incident trend, separate `resolved`/`dismissed` counts, separate `unread`/`unacknowledged` alerts |
| `/live-monitoring` | Live Monitoring | Browser webcam + backend USB/RTSP sessions, ticketed WS/MJPEG streams, YOLOv8 person detection, ByteTrack IDs, polygon zones, PPE status, activity heuristics |
| `/departments` | Departments | Full CRUD (code, name, description, status); score/status computed from active incidents |
| `/workers` | Worker Management | Full CRUD (code, name, department, zone, task, QR verification status) |
| `/safety-zones` | Safety Zones | Normalized `[0..1]` polygon editor (self-intersection rejected), restricted/danger/warning zones, stale-occupant pruning, history |
| `/incidents` | Incidents & Alerts | Automatic escalation, dedup protection, workflow (`open` → `acknowledged` → `investigating` → `resolved` / `dismissed`), audit trail |
| `/reports` | Reports & Analytics | Live SQL-aggregated KPIs, date/entity filters, selectable export section, sanitized CSV/XLSX/PDF downloads |
| `/safety-rules` | Safety Rules | Explicit Save workflow for policy rules + activity thresholds/cooldowns |
| `/scenarios` | Virtual Scenarios | Interactive frontend simulator (**demonstration only**) |
| `/settings` | Settings | `localStorage`-persisted UI preferences + live backend/AI readiness indicators |

## Quick Start (Local Development)

```powershell
# 1. Backend
cd "D:\WokerSafty AI\backend"
.\.venv\Scripts\uvicorn.exe main:app --reload --port 8000

# 2. Frontend (separate terminal)
cd "D:\WokerSafty AI"
npm.cmd run dev
```

Open `http://localhost:5173`. Local development runs with `AUTH_ENABLED=false` unless explicitly configured. **Production forces authentication ON and fails fast on unsafe settings.**

## Honest AI Capabilities
- **Available (`yolov8n.pt` COCO):** `person` detection, ByteTrack per-session tracking, polygon Safety Zone entry/exit monitoring, `mobile_phone_usage` (spatial + temporal heuristic), `running` (uncalibrated normalized speed heuristic).
- **Pending / Unavailable (custom models not present):** Helmet & safety vest PPE (`PPE_MODEL_PATH` unset → `pending`), fall detection, fire detection, smoke detection, machinery proximity, face recognition, LLM assistant, and external SMS/email/WhatsApp/push alerts.

## Documentation Index
- [SYSTEM_ARCHITECTURE.md](./SYSTEM_ARCHITECTURE.md)
- [API_DOCUMENTATION.md](./API_DOCUMENTATION.md)
- [DATABASE_DOCUMENTATION.md](./DATABASE_DOCUMENTATION.md)
- [INSTALLATION_GUIDE.md](./INSTALLATION_GUIDE.md)
- [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md)
- [KNOWN_LIMITATIONS.md](./KNOWN_LIMITATIONS.md)
