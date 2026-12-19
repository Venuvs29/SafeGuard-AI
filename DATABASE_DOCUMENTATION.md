# Database Documentation

## Engine & Runtime Settings
- **Default local DB:** `backend/worker_safety.db` (SQLite 3, `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`).
- **Production recommendation:** PostgreSQL for multi-user / multi-worker deployments.
- **Test isolation:** `CameraSessionManager` accepts an injected `session_factory`; `backend/tests/conftest.py` blocks direct fallback to production `SessionLocal()` during `pytest`.

## Alembic Migration History
| Revision | Purpose | Applied on Live DB? |
|---|---|---|
| `0001_initial_schema` | Core tables (`departments`, `zones`, `cameras`, `tasks`, `workers`, `ppe_requirements`, `safety_rules`, `detections`, `safety_events`, `alerts`) | Yes |
| `0002_add_tracking_tables` | `track_id` on `detections` + `person_tracks` | Yes |
| `0003_add_ppe_tracking` | `ppe_detections` + `ppe_compliance_records` | Yes |
| `0004_add_polygon_safety_zones` | `safety_zones` polygon table + `safety_zone_id`/`track_id`/`event_metadata` on `safety_events` | Yes |
| `0005_add_unsafe_activity_tables` | `activity_rules` + `activity_detections` | Yes |
| `0006_add_incident_workflow_fields` | Workflow fields (`title`, `category`, `confidence`, `dedup_key`, `dismissal_reason`, `status_history`, `acknowledged_at`) + alert `is_read`/`read_at`/`acknowledged_at` | **Yes (Current Live Head)** |
| `0007_add_fk_and_dedup_constraints` | Named FK `fk_safety_events_safety_zone_id_safety_zones` (`ON DELETE SET NULL`) + partial unique index `uq_safety_events_source_dedup_key` (`WHERE dedup_key IS NOT NULL AND dedup_key LIKE 'src:%'`) | **Pending operator approval** (verified upgrade/downgrade on temp DB copies) |

## Deduplication Strategy (Migration `0007`)
- **Exact source-event keys (`src:*`):** Enforced globally unique at DB level via partial unique index `uq_safety_events_source_dedup_key`. `IncidentService.create_validated_incident()` catches `IntegrityError`, rolls back, and returns the winning `(existing, False)` row.
- **Cooldown-based repeated events (`cam:*|sz:*|trk:*|type:*`):** Intentionally **not** globally unique so legitimate repeat events after cooldown expiry are preserved historically.

## Event Statuses & Active Calculations
- Valid statuses across `safety_events` and `EventStatusLiteral`: `open`, `acknowledged`, `investigating`, `resolved`, `dismissed`.
- Active/open counts and safety-score deductions exclude **both** `resolved` and `dismissed` (`CLOSED_EVENT_STATUSES`). Resolved and dismissed counts are exposed separately in dashboard and incident statistics.

## Camera Credential Storage
- `cameras.camera_source` stores sanitized/encrypted RTSP sources when `cryptography` is installed and `CAMERA_CREDENTIAL_KEY` is configured (`enc:fernet:v1:` envelope).
- Legacy plaintext rows remain readable; migrate safely with `backend/scripts/encrypt_camera_credentials.py --dry-run` then `--apply` after backing up the DB.
- Live `worker_safety.db` currently has **11 cameras, 0 containing embedded credentials**.

## Backup & Recovery
- Online backup script: `backend/scripts/backup_db.ps1` (uses SQLite `.backup()` API + `PRAGMA integrity_check`).
- Backups are stored in `backend/backups/` (gitignored; never delete backups before confirming a newer verified backup).
- Recovery: stop backend → replace `worker_safety.db` from verified backup (delete stale `-wal`/`-shm` files) → restart backend.
