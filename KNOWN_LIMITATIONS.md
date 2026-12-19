# Known Limitations

1. **Pretrained Base Model Scope (`yolov8n.pt`):**
   - Standard COCO classes support `person` and `cell phone` only.
   - `helmet`, `safety_vest`, `fire`, `smoke`, `machinery`, and `fall_detection` are **not** supported by `yolov8n.pt` and are explicitly reported as `pending` or `unavailable`.
2. **Custom PPE Model & Datasets Missing:**
   - `datasets/ppe_safety/` and `datasets/worker_safety/` contain scaffolding scripts only (0 images, 0 labels). No custom `.pt`/`.onnx` PPE weights exist on disk.
3. **Heuristic Activity Detections (Not Production-Validated):**
   - `mobile_phone_usage` and `running` rely on spatial/temporal heuristics on COCO `person`/`cell phone` boxes. `frame_is_stable` global-motion compensation (camera shake/PTZ) is not yet implemented, so camera movement can trigger false `running` events.
4. **No Worker Identity Linking (Face/QR Live Matching):**
   - ByteTrack track IDs are temporary per-session numeric IDs, never registered worker identities. `worker_id` stays `NULL` on AI-generated detections and incidents.
5. **RTSP Credential Encryption Pending Online Package Install:**
   - Fernet encryption envelope code and [encrypt_camera_credentials.py](./backend/scripts/encrypt_camera_credentials.py) are implemented and tested with a test double, but `cryptography` is not installed in the offline `.venv` and `CAMERA_CREDENTIAL_KEY` is unset. Live `worker_safety.db` currently has **0** camera rows containing credentials.
6. **Single-Worker Process-Local State (No Redis Adapter Yet):**
   - Rate limiting, single-use WS/stream tickets, camera capture sessions, ByteTrack state, zone occupancy, and activity cooldowns are process-local. Multi-worker deployments require Redis (shared limiter/ticket store) and PostgreSQL.
7. **Server-Side `_capture_loop()` Skips PPE Inference:**
   - Only browser-uploaded frames via `POST /api/vision/infer` invoke `ppe_service`. Mirror conditional PPE calls into `_capture_loop()` once custom PPE weights are trained.
8. **Offline Security Scans Pending:**
   - `pip-audit`, `npm audit`, and `eslint` package installation require online network access and could not be executed in the offline sandbox. Duplicate `opencv-python` + `opencv-python-headless` packages in `backend/.venv` should be consolidated when online.
9. **Non-Persisted Frontend Metadata Fields:**
   - Backend schemas do not store `department.manager`, `worker.role`, `worker.shift`, or `facilityZone.requiredPpe`; form dialogs state clearly which fields persist to the database.
10. **In-App Alerts Only & No LLM Assistant:**
    - SMS, email, WhatsApp, push notifications, and LLM incident reasoning are not implemented.
11. **Physical Hardware & Browser Testing Pending:**
    - Live Chrome/Edge webcam capture, USB disconnect/recovery, real RTSP/RTSPs cameras, cross-origin HTTPS `wss://`, and visual spreadsheet/PDF inspection must be tested on target hardware.
12. **Export Row Cap & UTC Dates:**
    - Excel and PDF table sections cap rows at 200 (PDF prints a visible truncation notice). Analytics date buckets use UTC.
13. **Virtual Scenarios Page:**
    - `/scenarios` is an interactive demonstration simulator only.
