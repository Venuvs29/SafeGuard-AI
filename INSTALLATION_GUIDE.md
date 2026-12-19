# Installation Guide

## Prerequisites
- **Python:** 3.11+ (tested on Python 3.13.7)
- **Node.js:** 20+ (tested on Node v24.14.0, npm 11.9.0)
- **Optional (production):** `cryptography` (RTSP encryption at rest), PostgreSQL (multi-user DB), Redis (multi-worker rate limiting & WS tickets)

## 1. Backend Setup
```powershell
cd "D:\WokerSafty AI\backend"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
# Optional: enable RTSP credential encryption & online CVE scanner
.\.venv\Scripts\pip.exe install "cryptography>=44.0.0,<46.0.0" pip-audit
# Copy environment template (never commit real .env files)
Copy-Item .env.example .env
```

> **Note:** Remove duplicate `opencv-python` if both `opencv-python` and `opencv-python-headless` are present:
> ```powershell
> .\.venv\Scripts\pip.exe uninstall -y opencv-python
> .\.venv\Scripts\pip.exe install --force-reinstall "opencv-python-headless>=4.10.0"
> ```

### Back Up Database Before Any Migration
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup_db.ps1
```
Run Alembic migrations only after confirming a verified backup:
```powershell
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe upgrade head
```

## 2. Frontend Setup
```powershell
cd "D:\WokerSafty AI"
npm.cmd install
# Optional: install ESLint deps for `npm run lint` (eslint.config.js is already included)
npm.cmd install -D eslint @eslint/js typescript-eslint eslint-plugin-react-hooks
Copy-Item .env.example .env
```

## 3. Run Locally
```powershell
# Terminal 1 — Backend
cd "D:\WokerSafty AI\backend"
.\.venv\Scripts\uvicorn.exe main:app --reload --port 8000

# Terminal 2 — Frontend
cd "D:\WokerSafty AI"
npm.cmd run dev
```

## 4. Verify Installation
```powershell
# Backend tests
cd "D:\WokerSafty AI\backend"
.\.venv\Scripts\pytest.exe -v

# Frontend unit tests, lint, and production build
cd "D:\WokerSafty AI"
npm.cmd test
npm.cmd run lint
npm.cmd run build
```
