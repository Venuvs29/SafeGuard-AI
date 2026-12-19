"""Automated tests for Step 4.4: Unsafe Activity Detection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.entities import ActivityDetection, Camera, Department, Zone
from app.services.activity_service import UnsafeActivityService, ensure_default_activity_rules
from app.services.vision_service import RawDetection


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()
    dept = Department(department_code="D1", department_name="Prod", description="", status="active")
    db.add(dept)
    db.flush()
    zone = Zone(zone_code="Z1", zone_name="Zone A", department_id=dept.id, description="", zone_type="general", zone_configuration={})
    db.add(zone)
    db.flush()
    cam1 = Camera(camera_code="C1", camera_name="Cam 1", department_id=dept.id, zone_id=zone.id, status="online")
    cam2 = Camera(camera_code="C2", camera_name="Cam 2", department_id=dept.id, zone_id=zone.id, status="online")
    db.add_all([cam1, cam2])
    db.commit()
    ensure_default_activity_rules(db)
    return db, cam1, cam2


FAKE_MODEL_INFO = {
    "loaded": True,
    "model_path": "yolov8n.pt",
    "model_classes": ["person", "cell phone", "chair"],
}


def test_mobile_phone_association_temporal_and_far_phone_ignored() -> None:
    db, cam1, _ = _make_memory_db()
    svc = UnsafeActivityService()
    track = [{"track_id": 1, "confidence": 0.92, "bounding_box": {"x1": 100, "y1": 100, "x2": 220, "y2": 400}}]

    with patch("app.services.activity_service.vision_service.get_model_info", return_value=FAKE_MODEL_INFO):
        # Far-away phone on a table -> MUST NOT trigger mobile_phone_usage
        far_phone = [RawDetection("cell phone", 0.85, 520, 300, 560, 340)]
        out_far = svc.evaluate_frame(db, cam1, "s1", far_phone, track)
        assert out_far == []

        # Near phone frame 1 -> 'suspected' (not persisted yet)
        near_phone = [RawDetection("cell phone", 0.81, 140, 180, 175, 225)]
        out1 = svc.evaluate_frame(db, cam1, "s1", near_phone, track)
        assert len(out1) == 1
        assert out1[0]["verification_status"] == "suspected"
        assert out1[0]["persisted"] is False

        # Near phone frame 2 -> 'detected' & persisted to SQLite!
        out2 = svc.evaluate_frame(db, cam1, "s1", near_phone, track)
        db.commit()
        assert len(out2) == 1
        assert out2[0]["verification_status"] == "detected"
        assert out2[0]["persisted"] is True

        # Frame 3 immediately after -> cooldown prevents duplicate DB row
        out3 = svc.evaluate_frame(db, cam1, "s1", near_phone, track)
        db.commit()
        assert out3[0]["persisted"] is False

    rows = db.scalars(select(ActivityDetection).where(ActivityDetection.activity_type == "mobile_phone_usage")).all()
    assert len(rows) == 1
    assert rows[0].worker_id is None
    assert rows[0].track_id == 1
    db.close()


def test_running_detection_temporal_stability_and_isolation() -> None:
    db, cam1, cam2 = _make_memory_db()
    svc = UnsafeActivityService()
    t0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)

    with patch("app.services.activity_service.vision_service.get_model_info", return_value=FAKE_MODEL_INFO):
        # Unstable camera frame MUST NOT trigger running
        res_unstable = svc.evaluate_frame(
            db,
            cam1,
            "s1",
            [],
            [{"track_id": 7, "confidence": 0.9, "bounding_box": {"x1": 100, "y1": 100, "x2": 160, "y2": 200}}],
            now=t0,
            frame_is_stable=False,
        )
        assert res_unstable == []

        # Slow walking (0.1 body-heights/sec) across 4 frames -> NO alert
        for i in range(4):
            res_walk = svc.evaluate_frame(
                db,
                cam1,
                "s1",
                [],
                [{"track_id": 5, "confidence": 0.9, "bounding_box": {"x1": 100 + i * 5, "y1": 100, "x2": 160 + i * 5, "y2": 200}}],
                now=t0 + timedelta(seconds=i * 0.5),
            )
            assert res_walk == []

        # Fast sustained running (height=100, dx=120px per 0.5s -> 2.4 body-h/s >= 1.6)
        emitted_all = []
        for i in range(4):
            res_run = svc.evaluate_frame(
                db,
                cam1,
                "s1",
                [],
                [{"track_id": 9, "confidence": 0.91, "bounding_box": {"x1": 20 + i * 120, "y1": 100, "x2": 80 + i * 120, "y2": 200}}],
                now=t0 + timedelta(seconds=i * 0.5),
            )
            emitted_all.extend(res_run)
        db.commit()

        assert any(e["verification_status"] == "detected" and e["persisted"] is True for e in emitted_all)

        # Camera isolation: cam2 has no prior motion history so single frame emits nothing
        res_c2 = svc.evaluate_frame(
            db,
            cam2,
            "s2",
            [],
            [{"track_id": 9, "confidence": 0.91, "bounding_box": {"x1": 500, "y1": 100, "x2": 560, "y2": 200}}],
            now=t0 + timedelta(seconds=2.0),
        )
        assert res_c2 == []

        # Session reset isolation
        res_reset = svc.evaluate_frame(
            db,
            cam1,
            "s_new_session",
            [],
            [{"track_id": 9, "confidence": 0.91, "bounding_box": {"x1": 50, "y1": 100, "x2": 110, "y2": 200}}],
            now=t0 + timedelta(seconds=2.5),
        )
        assert res_reset == []

    saved = db.scalars(select(ActivityDetection).where(ActivityDetection.activity_type == "running")).all()
    assert len(saved) == 1
    assert saved[0].worker_id is None
    assert "speed_body_heights_per_sec" in saved[0].evidence_metadata
    db.close()


def test_activities_api_capabilities_rules_and_fall_unavailable(client: TestClient) -> None:
    sup = client.get("/api/activities/supported?load=true")
    assert sup.status_code == 200
    body = sup.json()
    assert body["has_person_class"] is True
    assert body["has_cell_phone_class"] is True
    sup_types = {a["activity_type"] for a in body["supported_activities"]}
    unavail_types = {a["activity_type"] for a in body["unavailable_activities"]}
    assert "mobile_phone_usage" in sup_types
    assert "running" in sup_types
    assert "fall_detection" in unavail_types

    # Status endpoint reports Step 4.5 escalation enabled
    st = client.get("/api/activities/status?load=false").json()
    assert st["auto_incident_escalation"] == "enabled_step_4_5"

    # Cannot enable fall_detection without pose/action model
    bad_fall = client.put("/api/activities/rules/fall_detection", json={"enabled": True})
    assert bad_fall.status_code == 400

    # Update running rule threshold & cooldown
    upd = client.put(
        "/api/activities/rules/running",
        json={"cooldown_seconds": 20.0, "configuration": {"speed_threshold_body_heights_per_sec": 1.8}},
    )
    assert upd.status_code == 200
    assert upd.json()["cooldown_seconds"] == 20.0
    assert upd.json()["configuration"]["speed_threshold_body_heights_per_sec"] == 1.8

    # History endpoint works cleanly
    hist = client.get("/api/activities/history?activity_type=running")
    assert hist.status_code == 200
    assert isinstance(hist.json(), list)
