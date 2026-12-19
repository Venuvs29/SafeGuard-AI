# Deployment Guide

> **Safety Notice:** Do not expose this application publicly without HTTPS, authentication enabled, explicit CORS/host allowlists, network egress firewalls for RTSP cameras, online vulnerability scans (`pip-audit`, `npm audit`), and physical camera verification.

## 1. Recommended Production Architecture
```
[Browser / Operator]
        │  HTTPS (TLS 1.2+) / WSS
        ▼
[Reverse Proxy: Nginx / Caddy / Cloudflare]
  - TLS termination & HSTS
  - Distributed rate limiting
  - Static frontend hosting (dist/)
        │  Internal HTTP / WS
        ▼
[FastAPI Backend (single worker with SQLite; use PostgreSQL + Redis for >1 worker)]
  - HS256 JWT + scrypt auth, RBAC enforcement
  - Single-use 30s WS / MJPEG tickets
  - SSRF validation & IP pinning (plain rtsp://)
        │
        ├──▶ [PostgreSQL (recommended) / SQLite WAL (single-worker pilot)]
        └──▶ [Authorized Plant Camera VLAN (egress firewall: ports 554/322 only)]
```

## 2. Backend Environment Configuration (`backend/.env` — NEVER commit!)
```env
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg://user:password@db-host:5432/worker_safety
CORS_ORIGINS=https://safety.your-company.com
ALLOWED_HOSTS=api-safety.your-company.com
ENABLE_DOCS_IN_PRODUCTION=false
TRUST_PROXY_PROTO=true

# Mandatory authentication (NO default accounts!)
AUTH_ENABLED=true
AUTH_SECRET_KEY=<generate 48-byte urlsafe secret>
AUTH_USERS_JSON=[{"username":"ops_admin","password_hash":"scrypt$...","role":"admin"}]
AUTH_ACCESS_TOKEN_MINUTES=60
WS_TICKET_TTL_SECONDS=30
# Optional service-to-service key (admin role):
# API_KEY=<min 16+ char strong random secret>

# Camera SSRF & credential protection
CAMERA_ALLOWED_RTSP_HOSTS=192.168.10.0/24,10.0.10.0/24
CAMERA_ALLOW_PRIVATE_RTSP=false
CAMERA_ALLOW_SOURCE_OVERRIDE=false
CAMERA_CREDENTIAL_KEY=<Fernet key from cryptography.fernet.Fernet.generate_key()>
REQUIRE_CAMERA_ENCRYPTION=true

# Multi-worker guard (set true once Redis adapter is deployed)
REQUIRE_SHARED_SECURITY_STORE=false
```

### Provisioning Administrator & Operator Accounts
```powershell
cd "D:\WokerSafty AI\backend"
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
.\.venv\Scripts\python.exe -m app.core.security hash-password
```
Never reuse monitored worker records (`workers` table) as login accounts.

### Encrypting Legacy Plaintext RTSP Credentials
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/backup_db.ps1
.\.venv\Scripts\python.exe scripts/encrypt_camera_credentials.py --dry-run
.\.venv\Scripts\python.exe scripts/encrypt_camera_credentials.py --apply
```

## 3. Frontend Environment (`.env.production`)
```env
# NEVER place secrets, API keys, or signing keys in VITE_* variables!
VITE_API_BASE_URL=https://api-safety.your-company.com/api
```
Build with `npm.cmd run build` and serve `dist/` behind HTTPS with SPA fallback (`try_files $uri /index.html`).

## 4. Network & Egress Firewall Rules (Mandatory for RTSP/RTSPS)
- Allow outbound TCP/UDP only to your authorized plant camera VLAN on RTSP (`554`) / RTSPS (`322`) ports.
- Explicitly deny outbound access from the backend host to `127.0.0.0/8`, `::1`, `169.254.0.0/16` (cloud metadata), `100.100.100.200`, and unrelated internal corporate subnets.
- `rtsps://` keeps hostnames intact for TLS certificate validation; egress firewalling provides defense-in-depth against DNS rebinding.

## 5. Single-Worker vs. Multi-Worker Requirements
- **Single-worker pilot (`--workers 1`):** Built-in process-local rate limiter, single-use WS/stream tickets, camera capture sessions, and SQLite WAL work cleanly.
- **Multi-worker / scaled production:** **Do not** run `--workers > 1` with SQLite or in-memory stores. Migrate to **PostgreSQL** and place **Redis / reverse-proxy** rate limiting and shared ticket storage in front of FastAPI.

## 6. Database Backup, Recovery & Migration Procedure
1. Back up online before any migration: `powershell -NoProfile -ExecutionPolicy Bypass -File backend/scripts/backup_db.ps1`
2. Verify `Integrity: [('ok',)]` on the generated backup in `backend/backups/`.
3. Check current revision: `alembic current`
4. Apply pending migrations (e.g., `0007_add_fk_and_dedup_constraints`): `alembic upgrade head`
5. Verify with `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
6. **Recovery:** Stop backend → copy verified backup over `worker_safety.db` (remove stale `-wal`/`-shm` files) → restart backend.

## 7. Pre-Launch Checklist
- [ ] `pip-audit -r requirements.txt` and `npm audit --omit=dev` clean
- [ ] `npm run lint`, `npm test`, `npm run build`, and `pytest -v` green
- [ ] `cryptography` installed, `CAMERA_CREDENTIAL_KEY` set, `REQUIRE_CAMERA_ENCRYPTION=true`
- [ ] Migration `0007` applied after verified backup
- [ ] Physical webcam, USB, and RTSP/RTSPs cameras tested on target hardware
- [ ] Browser login, WS ticket, MJPEG stream, RBAC (`viewer`/`operator`/`admin`), and exports verified over HTTPS
