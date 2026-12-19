"""Step 6 tests: Security headers, optional API key, upload validation, and health metadata."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.database.session import Base, get_db
from app.models.entities import Camera, Department, Zone
from main import create_app


def _make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    app = create_app()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSession


def test_health_metadata_and_security_headers():
    client, _ = _make_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == "1.0.0"
    assert body["database"] == "connected"
    assert body["ai_modules"] != "not_integrated_step_2"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_optional_api_key_enforcement(monkeypatch):
    client, _ = _make_client()
    settings = get_settings()
    monkeypatch.setattr(settings, "api_key", "test-secret-key-12345")

    # /api/health remains open for load balancer / readiness probes
    assert client.get("/api/health").status_code == 200
    # Protected API routes reject missing or wrong key
    assert client.get("/api/departments").status_code == 401
    assert client.get("/api/departments", headers={"X-API-Key": "wrong"}).status_code == 401
    # Valid key succeeds
    assert client.get("/api/departments", headers={"X-API-Key": "test-secret-key-12345"}).status_code == 200


def test_vision_upload_mime_and_size_validation(monkeypatch):
    client, TestingSession = _make_client()
    with TestingSession() as db:
        d = Department(department_code="PRD", department_name="Production", status="active")
        db.add(d)
        db.flush()
        z = Zone(zone_code="Z1", zone_name="Zone 1", department_id=d.id, zone_type="general")
        db.add(z)
        db.flush()
        c = Camera(camera_code="CAM-01", camera_name="Cam 1", department_id=d.id, zone_id=z.id, status="online")
        db.add(c)
        db.commit()
        cam_id = c.id

    # Unsupported MIME type rejected (415)
    bad_mime = client.post(
        "/api/vision/infer",
        data={"camera_id": str(cam_id)},
        files={"frame": ("script.txt", b"hello world", "text/plain")},
    )
    assert bad_mime.status_code == 415

    # Oversized upload rejected (413)
    settings = get_settings()
    monkeypatch.setattr(settings, "max_upload_bytes", 16)
    too_big = client.post(
        "/api/vision/infer",
        data={"camera_id": str(cam_id)},
        files={"frame": ("big.jpg", b"\xff" * 32, "image/jpeg")},
    )
    assert too_big.status_code == 413
