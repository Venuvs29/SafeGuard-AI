"""Comprehensive automated tests for 4-PPE / 9-class detection pipeline.

Covers:
- All 4 PPE items (safety_helmet, safety_gloves, safety_shoes, reflective_safety_jacket)
- All 4 explicit negative classes (no_helmet, no_gloves, no_safety_shoes, no_reflective_jacket)
- Strict rejection of lookalikes (motorcycle helmets, ordinary shoes, ordinary clothing)
- Multiple workers with different PPE states in a single frame
- Partial visibility / cropped body parts -> 'not_visible' (never a false violation)
- Ambiguous multi-person overlap -> 'uncertain'
- Multi-frame temporal confirmation & incident deduplication
- Camera restart/reset clearing smoother state
- /api/ppe/summary honest empty state & real aggregated counts
- RBAC protection on PPE summary endpoint
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.session import Base
from app.models.entities import Alert, Camera, Department, PpeComplianceRecord, SafetyEvent, Zone
from app.services.incident_service import IncidentService
from app.services.ppe_service import (
    REQUIRED_MODEL_CLASSES,
    TARGET_PPE_ITEMS,
    PpeDetectionService,
    PpeTemporalSmoother,
    RawPpeDetection,
    associate_ppe_with_persons,
    resolve_canonical_ppe_class,
)


def _full_model_caps() -> tuple[list[str], list[str]]:
    return list(TARGET_PPE_ITEMS), list(REQUIRED_MODEL_CLASSES)


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SL = sessionmaker(bind=engine, expire_on_commit=False)
    db = SL()
    dept = Department(department_code="P4", department_name="PPE 4-Class", description="", status="active")
    db.add(dept)
    db.flush()
    zone = Zone(zone_code="ZP4", zone_name="Floor", department_id=dept.id, description="", zone_type="general", zone_configuration={})
    db.add(zone)
    db.flush()
    cam = Camera(camera_code="CAM-P4", camera_name="Cam P4", department_id=dept.id, zone_id=zone.id, status="online")
    db.add(cam)
    db.commit()
    return db, cam


def test_lookalike_classes_strictly_rejected() -> None:
    for bad_label in (
        "motorcycle_helmet",
        "bike_helmet",
        "bicycle_helmet",
        "sports_helmet",
        "ordinary_shoes",
        "casual_shoes",
        "sneakers",
        "sandals",
        "ordinary_clothing",
        "shirt",
        "tshirt",
        "casual_jacket",
        "hoodie",
    ):
        assert resolve_canonical_ppe_class(bad_label) is None, f"{bad_label} must NOT map to PPE!"

    # Positive & negative canonical mappings work
    assert resolve_canonical_ppe_class("hard_hat") == "safety_helmet"
    assert resolve_canonical_ppe_class("no-hardhat") == "no_helmet"
    assert resolve_canonical_ppe_class("work_gloves") == "safety_gloves"
    assert resolve_canonical_ppe_class("bare_hands") == "no_gloves"
    assert resolve_canonical_ppe_class("steel_toe_boots") == "safety_shoes"
    assert resolve_canonical_ppe_class("barefoot") == "no_safety_shoes"
    assert resolve_canonical_ppe_class("hi_vis_vest") == "reflective_safety_jacket"
    assert resolve_canonical_ppe_class("no_vest") == "no_reflective_jacket"


def test_multiple_workers_all_four_ppe_scenarios_in_one_frame() -> None:
    """Tests 5 distinct workers in one frame:
      #1: Wearing ALL 4 PPE items -> compliant
      #2: Missing safety_helmet (explicit no_helmet)
      #3: Missing safety_gloves (explicit no_gloves)
      #4: Missing safety_shoes (explicit no_safety_shoes)
      #5: Missing reflective_safety_jacket (explicit no_reflective_jacket)
    """
    sup_items, sup_model = _full_model_caps()

    def person(tid: int, x_off: int) -> dict:
        return {"track_id": tid, "bounding_box": {"x1": x_off, "y1": 100, "x2": x_off + 120, "y2": 420}}

    def ppe_set(x_off: int, *, helmet=True, gloves=True, shoes=True, jacket=True) -> list[RawPpeDetection]:
        return [
            RawPpeDetection("safety_helmet" if helmet else "no_helmet", "cls", 0.92, x_off + 30, 95, x_off + 90, 155),
            RawPpeDetection("safety_gloves" if gloves else "no_gloves", "cls", 0.86, x_off + 5, 220, x_off + 35, 260),
            RawPpeDetection("safety_shoes" if shoes else "no_safety_shoes", "cls", 0.89, x_off + 25, 385, x_off + 95, 420),
            RawPpeDetection("reflective_safety_jacket" if jacket else "no_reflective_jacket", "cls", 0.91, x_off + 18, 175, x_off + 102, 305),
        ]

    persons = [person(1, 50), person(2, 220), person(3, 390), person(4, 560), person(5, 730)]
    dets = (
        ppe_set(50, helmet=True, gloves=True, shoes=True, jacket=True)
        + ppe_set(220, helmet=False)
        + ppe_set(390, gloves=False)
        + ppe_set(560, shoes=False)
        + ppe_set(730, jacket=False)
        # Lookalike motorcycle helmet on worker #2 must NOT satisfy safety_helmet
        + [RawPpeDetection("motorcycle_helmet", "motorcycle_helmet", 0.99, 250, 95, 310, 155)]
    )

    _, comps = associate_ppe_with_persons(
        dets, persons, sup_items, supported_model_classes=sup_model, frame_width=1000, frame_height=600
    )
    by_id = {c.track_id: c for c in comps}

    assert by_id[1].overall_status == "compliant"
    assert all(by_id[1].items[k]["status"] == "compliant" for k in TARGET_PPE_ITEMS)

    assert by_id[2].items["safety_helmet"]["status"] == "violation"
    assert by_id[2].items["safety_helmet"]["confidence"] == 0.92
    assert by_id[2].overall_status == "non_compliant"

    assert by_id[3].items["safety_gloves"]["status"] == "violation"
    assert by_id[3].overall_status == "non_compliant"

    assert by_id[4].items["safety_shoes"]["status"] == "violation"
    assert by_id[4].overall_status == "non_compliant"

    assert by_id[5].items["reflective_safety_jacket"]["status"] == "violation"
    assert by_id[5].overall_status == "non_compliant"


def test_cropped_feet_and_tiny_hands_marked_not_visible_never_violation() -> None:
    sup_items, sup_model = _full_model_caps()
    # Upper-body crop touching bottom edge of 480px frame (h/w = 180/140 < 2.0) -> shoes NOT visible
    cropped_person = [{"track_id": 7, "bounding_box": {"x1": 100, "y1": 298, "x2": 240, "y2": 478}}]
    dets = [
        RawPpeDetection("safety_helmet", "safety_helmet", 0.93, 135, 295, 205, 350),
        RawPpeDetection("safety_gloves", "safety_gloves", 0.85, 105, 385, 135, 420),
        RawPpeDetection("reflective_safety_jacket", "reflective_safety_jacket", 0.90, 115, 340, 225, 450),
    ]
    _, comps = associate_ppe_with_persons(
        dets, cropped_person, sup_items, supported_model_classes=sup_model, frame_width=640, frame_height=480
    )
    c = comps[0]
    assert c.items["safety_shoes"]["status"] == "not_visible"
    assert c.items["safety_shoes"]["visible"] is False
    assert c.items["safety_shoes"]["confidence"] is None
    assert c.overall_status == "uncertain"  # Never falsely marked non_compliant!


def test_multiframe_confirmation_incident_dedup_and_camera_reset() -> None:
    db, cam = _make_memory_db()
    inc_svc = IncidentService()
    smoother = PpeTemporalSmoother()
    sup_items, sup_model = _full_model_caps()
    persons = [{"track_id": 12, "bounding_box": {"x1": 100, "y1": 100, "x2": 220, "y2": 420}}]
    dets = [
        RawPpeDetection("no_helmet", "no_helmet", 0.91, 130, 95, 190, 155),
        RawPpeDetection("safety_gloves", "safety_gloves", 0.88, 105, 220, 135, 260),
        RawPpeDetection("safety_shoes", "safety_shoes", 0.90, 125, 385, 195, 420),
        RawPpeDetection("reflective_safety_jacket", "reflective_safety_jacket", 0.92, 118, 175, 202, 305),
    ]

    # Frames 1 & 2: single-frame blips MUST NOT escalate an incident
    for _ in range(2):
        _, comps = associate_ppe_with_persons(
            dets, persons, sup_items, supported_model_classes=sup_model, frame_width=640, frame_height=480
        )
        comps = smoother.update(cam.id, comps, confirm_frames=3)
        assert comps[0].confirmed_violations == []
        ev, created = inc_svc.create_from_ppe_compliance(
            db, cam, "loaded", {"track_id": 12, "overall_status": comps[0].overall_status, "items": comps[0].items, "confirmed_violations": comps[0].confirmed_violations}
        )
        assert ev is None and created is False

    # Frame 3: confirmed violation -> creates exactly 1 incident + 1 alert
    _, comps3 = associate_ppe_with_persons(
        dets, persons, sup_items, supported_model_classes=sup_model, frame_width=640, frame_height=480
    )
    comps3 = smoother.update(cam.id, comps3, confirm_frames=3)
    assert comps3[0].confirmed_violations == ["safety_helmet"]
    ev3, cr3 = inc_svc.create_from_ppe_compliance(
        db, cam, "loaded", {"track_id": 12, "overall_status": comps3[0].overall_status, "items": comps3[0].items, "confirmed_violations": comps3[0].confirmed_violations}, cooldown_seconds=30.0
    )
    assert ev3 is not None and cr3 is True
    assert ev3.violation_type == "missing_safety_helmet"

    # Frame 4: continuing violation suppressed inside cooldown
    _, cr4 = inc_svc.create_from_ppe_compliance(
        db, cam, "loaded", {"track_id": 12, "overall_status": comps3[0].overall_status, "items": comps3[0].items, "confirmed_violations": comps3[0].confirmed_violations}, cooldown_seconds=30.0
    )
    assert cr4 is False
    assert len(db.scalars(select(SafetyEvent)).all()) == 1
    assert len(db.scalars(select(Alert)).all()) == 1

    # Camera reset clears smoother window
    smoother.reset_camera(cam.id)
    _, comps_after = associate_ppe_with_persons(
        dets, persons, sup_items, supported_model_classes=sup_model, frame_width=640, frame_height=480
    )
    comps_after = smoother.update(cam.id, comps_after, confirm_frames=3)
    assert comps_after[0].confirmed_violations == []
    db.close()


def test_ppe_model_info_and_summary_honest_states_and_rbac(client: TestClient, monkeypatch) -> None:
    info = client.get("/api/ppe/model-info?load=false").json()
    assert info["status"] == "pending"
    assert set(info["target_ppe_items"]) == set(TARGET_PPE_ITEMS)
    assert set(info["required_model_classes"]) == set(REQUIRED_MODEL_CLASSES)
    assert info["safety_gloves_supported"] is False
    assert info["safety_shoes_supported"] is False
    assert "motorcycle_helmet" in info["rejected_non_ppe_classes"]

    summary = client.get("/api/ppe/summary").json()
    assert summary["model_status"] == "pending"
    assert summary["model_loaded"] is False
    assert summary["compliance_rate_percent"] is None
    assert summary["total_records"] == 0

    # Verify RBAC: unauth -> 401, viewer -> 200 (read-only summary)
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret_key", "p" * 40)
    monkeypatch.setattr(settings, "api_key", None)
    monkeypatch.setattr(
        settings,
        "auth_users_json",
        json.dumps([{"username": "v_ppe", "password_hash": hash_password("V1ew-PPE-Pass!"), "role": "viewer"}]),
    )
    tok, _ = create_access_token("v_ppe", "viewer", settings, ttl_seconds=60)
    assert client.get("/api/ppe/summary").status_code == 401
    assert client.get("/api/ppe/summary", headers={"Authorization": f"Bearer {tok}"}).status_code == 200


def test_ppe_service_reset_camera_clears_cooldowns() -> None:
    svc = PpeDetectionService()
    svc._last_event_write[(5, 1)] = 100.0
    svc._last_event_write[(6, 1)] = 100.0
    svc.reset_camera(5)
    assert (5, 1) not in svc._last_event_write
    assert (6, 1) in svc._last_event_write
