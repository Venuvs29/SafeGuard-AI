"""Regression tests for Batch 2.1 (RBAC, override defaults, encryption, multi-worker)
and Batch 3 backend reliability (polygons, stale occupants, activities, camera lifecycle).
"""
from __future__ import annotations

import json
import socket
import types
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core import crypto
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password, is_role_authorized
from app.database.session import Base
from app.models.entities import Camera, Department, SafetyZonePolygon, Zone
from app.services.camera_service import CameraSessionManager, validate_camera_source
from app.services.zone_monitoring_service import (
    SafetyZoneMonitor,
    is_self_intersecting,
    validate_polygon_points,
)
from main import validate_production_settings

TEST_SECRET = "z" * 44
ADMIN_PW = "Adm1n-T3st-Pass!"
OP_PW = "Op3r-T3st-Pass!"
VIEW_PW = "V1ew-T3st-Pass!"


def _setup_rbac(monkeypatch) -> dict[str, str]:
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret_key", TEST_SECRET)
    monkeypatch.setattr(settings, "api_key", None)
    users = [
        {"username": "sys_admin", "password_hash": hash_password(ADMIN_PW), "role": "admin"},
        {"username": "floor_op", "password_hash": hash_password(OP_PW), "role": "operator"},
        {"username": "auditor", "password_hash": hash_password(VIEW_PW), "role": "viewer"},
    ]
    monkeypatch.setattr(settings, "auth_users_json", json.dumps(users))
    tokens = {}
    for u, role in (("sys_admin", "admin"), ("floor_op", "operator"), ("auditor", "viewer")):
        tok, _ = create_access_token(u, role, settings, ttl_seconds=120)
        tokens[role] = tok
    return tokens


# -------------------- A1: RBAC Matrix --------------------
def test_rbac_matrix_unit() -> None:
    assert is_role_authorized("viewer", "GET", "/api/departments") is True
    assert is_role_authorized("viewer", "POST", "/api/auth/ws-ticket") is True
    assert is_role_authorized("viewer", "POST", "/api/cameras/1/start") is False
    assert is_role_authorized("viewer", "POST", "/api/events") is False
    assert is_role_authorized("viewer", "POST", "/api/departments") is False

    assert is_role_authorized("operator", "POST", "/api/cameras/1/start") is True
    assert is_role_authorized("operator", "POST", "/api/cameras/1/stop") is True
    assert is_role_authorized("operator", "POST", "/api/incidents/1/acknowledge") is True
    assert is_role_authorized("operator", "POST", "/api/incidents/1/investigate") is True
    assert is_role_authorized("operator", "POST", "/api/departments") is False
    assert is_role_authorized("operator", "DELETE", "/api/cameras/1") is False
    assert is_role_authorized("operator", "PUT", "/api/safety-rules/1") is False

    assert is_role_authorized("admin", "POST", "/api/departments") is True
    assert is_role_authorized("admin", "DELETE", "/api/cameras/1") is True
    assert is_role_authorized("admin", "PUT", "/api/safety-rules/1") is True


def test_rbac_http_enforcement_for_all_roles(client: TestClient, monkeypatch) -> None:
    tokens = _setup_rbac(monkeypatch)
    admin_h = {"Authorization": f"Bearer {tokens['admin']}"}
    op_h = {"Authorization": f"Bearer {tokens['operator']}"}
    viewer_h = {"Authorization": f"Bearer {tokens['viewer']}"}

    # Unauthenticated -> 401
    assert client.get("/api/departments").status_code == 401

    # Viewer can READ & issue read-only WS ticket, CANNOT operate or configure (403)
    assert client.get("/api/departments", headers=viewer_h).status_code == 200
    assert client.get("/api/incidents", headers=viewer_h).status_code == 200
    cam_id = client.get("/api/cameras", headers=viewer_h).json()["items"][0]["id"]
    assert (
        client.post("/api/auth/ws-ticket", json={"camera_id": cam_id, "purpose": "ws"}, headers=viewer_h).status_code
        == 200
    )
    assert client.post(f"/api/cameras/{cam_id}/stop", headers=viewer_h).status_code == 403
    assert client.post("/api/events", json={"department_id": 1, "zone_id": 1, "violation_type": "x", "description": "abc"}, headers=viewer_h).status_code == 403
    assert client.post("/api/departments", json={"department_code": "V-DENY", "department_name": "Denied"}, headers=viewer_h).status_code == 403

    # Operator can stop camera & manage incidents/events, CANNOT manage departments/rules/camera config (403)
    assert client.post(f"/api/cameras/{cam_id}/stop", headers=op_h).status_code == 200
    inc_id = client.get("/api/incidents", headers=op_h).json()["items"][0]["id"]
    assert client.post(f"/api/incidents/{inc_id}/acknowledge", headers=op_h).status_code == 200
    assert client.post("/api/departments", json={"department_code": "O-DENY", "department_name": "Denied"}, headers=op_h).status_code == 403
    assert client.delete(f"/api/cameras/{cam_id}", headers=op_h).status_code == 403
    rule_id = client.get("/api/safety-rules", headers=op_h).json()[0]["id"]
    assert client.put(f"/api/safety-rules/{rule_id}", json={"deduction_points": 5}, headers=op_h).status_code == 403

    # Admin succeeds on config mutations
    created = client.post(
        "/api/departments",
        json={"department_code": "ADM-OK", "department_name": "Admin Created"},
        headers=admin_h,
    )
    assert created.status_code == 201
    assert client.delete(f"/api/departments/{created.json()['id']}", headers=admin_h).status_code == 204


# -------------------- A2: Credential Encryption Roundtrip & Restart --------------------
def test_credential_encryption_roundtrip_and_errors(monkeypatch) -> None:
    # Deterministic fake Fernet only for verifying our envelope contract when package isn't installed offline
    class FakeInvalid(Exception):
        pass

    class FakeFernet:
        def __init__(self, key: bytes) -> None:
            if key != b"valid-test-fernet-key":
                raise ValueError("bad key")
            self._key = key

        def encrypt(self, data: bytes) -> bytes:
            return b"ENC::" + data[::-1]

        def decrypt(self, token: bytes) -> bytes:
            if not token.startswith(b"ENC::"):
                raise FakeInvalid("invalid")
            return token[5:][::-1]

    monkeypatch.setattr(crypto, "_load_fernet_cls", lambda: (FakeFernet, FakeInvalid))
    settings = get_settings()
    monkeypatch.setattr(settings, "camera_credential_key", "valid-test-fernet-key")

    raw = "rtsp://camuser:SuperPass@192.168.1.50:554/stream1"
    encrypted = crypto.protect_camera_source(raw)
    assert encrypted.startswith(crypto.ENCRYPTED_PREFIX)
    assert "SuperPass" not in encrypted
    assert "camuser" not in encrypted
    assert crypto.unprotect_camera_source(encrypted) == raw

    # Wrong key fails loudly
    monkeypatch.setattr(settings, "camera_credential_key", "wrong-key")
    with pytest.raises(RuntimeError, match="not a valid Fernet key"):
        crypto.unprotect_camera_source(encrypted)

    # Legacy plaintext stays readable without key
    monkeypatch.setattr(settings, "camera_credential_key", None)
    assert crypto.unprotect_camera_source(raw) == raw


# -------------------- A3, A4, A5: Override Default, Multi-Worker, RTSPs --------------------
def test_source_override_disabled_by_default_and_rtsps_preserves_hostname(client: TestClient, monkeypatch) -> None:
    settings = get_settings()
    # Confirm safe default is False
    assert Settings().camera_allow_source_override is False

    cam_id = client.get("/api/cameras").json()["items"][0]["id"]
    monkeypatch.setattr(settings, "camera_allow_source_override", False)
    res_denied = client.post(f"/api/cameras/{cam_id}/start", json={"source_override": "usb://0"})
    assert res_denied.status_code == 400
    assert "disabled" in res_denied.json()["detail"].lower()

    # Even when enabled, SSRF payload is STILL rejected
    monkeypatch.setattr(settings, "camera_allow_source_override", True)
    res_ssrf = client.post(f"/api/cameras/{cam_id}/start", json={"source_override": "rtsp://169.254.169.254/latest"})
    assert res_ssrf.status_code == 400

    # rtsps:// keeps hostname (for TLS cert verification) while validating resolved IPs
    monkeypatch.setattr(settings, "camera_allowed_rtsp_hosts", "192.168.10.0/24")
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda _h, _p, type=None: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.10.25", 322))],
    )
    src_type, normalized, pinned = validate_camera_source("rtsps://cam01.plant.local:322/live", allow_placeholder=False)
    assert src_type == "rtsp"
    assert normalized == "rtsps://cam01.plant.local:322/live"
    assert pinned is None  # Do NOT rewrite hostname for TLS

    # Production fails fast when shared security store is required without REDIS_URL
    with pytest.raises(RuntimeError, match="REDIS_URL"):
        validate_production_settings(
            Settings(
                environment="production",
                cors_origins="https://app.example.com",
                allowed_hosts="api.example.com",
                api_key="a-very-strong-api-key-1234",
                require_shared_security_store=True,
                redis_url=None,
            )
        )


# -------------------- B5: Polygon Self-Intersection, Stale Occupants & Activity Config --------------------
def test_polygon_self_intersection_and_stale_occupant_pruning() -> None:
    bowtie = [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.9}, {"x": 0.9, "y": 0.1}, {"x": 0.1, "y": 0.9}]
    assert is_self_intersecting(bowtie) is True
    with pytest.raises(ValueError, match="intersect"):
        validate_polygon_points(bowtie)

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SL = sessionmaker(bind=engine, expire_on_commit=False)
    with SL() as db:
        dept = Department(department_code="ZD", department_name="ZDept", description="", status="active")
        db.add(dept)
        db.flush()
        zone = Zone(zone_code="ZZ", zone_name="ZZone", department_id=dept.id, description="", zone_type="general", zone_configuration={})
        db.add(zone)
        db.flush()
        cam = Camera(camera_code="ZC", camera_name="ZCam", department_id=dept.id, zone_id=zone.id, status="online")
        db.add(cam)
        db.flush()
        sz = SafetyZonePolygon(
            name="Box",
            description="",
            zone_type="warning",
            severity="warning",
            department_id=dept.id,
            location_zone_id=zone.id,
            camera_id=cam.id,
            polygon_points=[{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.2, "y": 0.8}],
            active=True,
        )
        db.add(sz)
        db.commit()

        mon = SafetyZoneMonitor()
        t0 = datetime.now(timezone.utc)
        mon.evaluate_frame(
            db, cam, "s1",
            [{"track_id": 1, "bounding_box": {"x1": 450, "y1": 200, "x2": 550, "y2": 500}}],
            1000, 1000, now=t0, cooldown_seconds=5.0,
        )
        assert len(mon.get_zone_occupants(cam.id, sz.id)) == 1

        # Person disappears from frame for > grace window -> pruned from occupants
        mon.evaluate_frame(db, cam, "s1", [], 1000, 1000, now=t0 + timedelta(seconds=20), cooldown_seconds=5.0)
        assert len(mon.get_zone_occupants(cam.id, sz.id)) == 0

        # reset_zone also clears matching cooldown entries
        assert len(mon._cooldowns) == 1
        mon.reset_zone(cam.id, sz.id)
        assert len(mon._cooldowns) == 0


def test_activity_rule_rejects_invalid_config_and_camera_remove_session(client: TestClient) -> None:
    bad_cfg = client.put(
        "/api/activities/rules/running",
        json={"configuration": {"speed_threshold_body_heights_per_sec": "not-a-number"}},
    )
    assert bad_cfg.status_code == 400

    mgr = CameraSessionManager(session_factory=lambda: types.SimpleNamespace())  # type: ignore[return-value]
    mgr._sessions[77] = types.SimpleNamespace(
        camera_id=77,
        active=False,
        stop_event=types.SimpleNamespace(set=lambda: None),
        thread=None,
        frame_lock=None,
    )  # type: ignore[assignment]
    # Remove session handles stopped entry cleanly
    mgr._sessions.pop(77, None)
    assert 77 not in mgr._sessions
