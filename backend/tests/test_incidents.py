"""Automated tests for Step 4.5: Automatic Incidents & Alerts."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.entities import Alert, Camera, Department, SafetyEvent, SafetyZonePolygon, Zone
from app.services.incident_service import IncidentService
from app.services.zone_monitoring_service import SafetyZoneMonitor


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()
    dept = Department(department_code="D1", department_name="Production", description="", status="active")
    db.add(dept)
    db.flush()
    zone = Zone(zone_code="Z1", zone_name="Bay A", department_id=dept.id, description="", zone_type="machinery", zone_configuration={})
    db.add(zone)
    db.flush()
    cam = Camera(camera_code="CAM-X", camera_name="Cam X", department_id=dept.id, zone_id=zone.id, status="online")
    db.add(cam)
    db.commit()
    return db, SessionLocal, dept, zone, cam


def test_zone_entry_creates_incident_and_alert() -> None:
    db, _, dept, zone, cam = _make_memory_db()
    poly = [{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}, {"x": 0.2, "y": 0.8}]
    sz_r = SafetyZonePolygon(
        name="Restricted Bay",
        description="",
        zone_type="restricted",
        severity="critical",
        department_id=dept.id,
        location_zone_id=zone.id,
        camera_id=cam.id,
        polygon_points=poly,
        active=True,
    )
    sz_d = SafetyZonePolygon(
        name="Danger Press",
        description="",
        zone_type="danger",
        severity="emergency",
        department_id=dept.id,
        location_zone_id=zone.id,
        camera_id=cam.id,
        polygon_points=poly,
        active=True,
    )
    db.add_all([sz_r, sz_d])
    db.commit()

    monitor = SafetyZoneMonitor()
    p_in = [{"track_id": 4, "bounding_box": {"x1": 450, "y1": 200, "x2": 550, "y2": 500}}]
    _, _, events = monitor.evaluate_frame(db, cam, "s1", p_in, 1000, 1000, cooldown_seconds=10.0)
    db.commit()

    assert len(events) == 2
    saved = db.scalars(select(SafetyEvent)).all()
    assert len(saved) == 2
    assert {e.category for e in saved} == {"safety_zone"}
    assert all(e.worker_id is None for e in saved)
    alerts = db.scalars(select(Alert)).all()
    assert len(alerts) == 2
    assert all(a.is_read is False for a in alerts)
    db.close()


def test_activity_and_ppe_validation_and_cooldown() -> None:
    db, _, _, _, cam = _make_memory_db()
    svc = IncidentService()

    # Suspected activity MUST NOT create an incident
    ev_susp, created_susp = svc.create_from_activity(
        db,
        cam,
        {"id": 1, "activity_type": "mobile_phone_usage", "verification_status": "suspected", "severity": "warning", "track_id": 1, "confidence": 0.72},
    )
    assert ev_susp is None and created_susp is False

    # PPE pending / unavailable / uncertain MUST NOT create an incident
    for bad_status in ("pending", "unavailable"):
        ev_p, cr_p = svc.create_from_ppe_compliance(
            db, cam, bad_status, {"track_id": 1, "overall_status": "non_compliant", "helmet_status": "not_detected"}
        )
        assert ev_p is None and cr_p is False
    ev_u, cr_u = svc.create_from_ppe_compliance(
        db, cam, "loaded", {"track_id": 1, "overall_status": "uncertain", "helmet_status": "uncertain"}
    )
    assert ev_u is None and cr_u is False

    # Confirmed mobile phone usage -> creates incident + alert
    ev1, created1 = svc.create_from_activity(
        db,
        cam,
        {"id": 10, "activity_type": "mobile_phone_usage", "verification_status": "detected", "severity": "warning", "track_id": 2, "confidence": 0.88},
        cooldown_seconds=30.0,
    )
    assert ev1 is not None and created1 is True

    # Duplicate exact source key -> suppressed!
    ev_dup, created_dup = svc.create_from_activity(
        db,
        cam,
        {"id": 10, "activity_type": "mobile_phone_usage", "verification_status": "detected", "severity": "warning", "track_id": 2, "confidence": 0.89},
        cooldown_seconds=30.0,
    )
    assert created_dup is False and ev_dup is not None and ev_dup.id == ev1.id

    # Confirmed running -> creates incident + alert
    t0 = datetime.now(timezone.utc)
    ev_run1, cr_run1 = svc.create_validated_incident(
        db,
        camera=cam,
        violation_type="running",
        severity="warning",
        description="Confirmed running",
        source_type="unsafe_activity_monitor",
        track_id=3,
        timestamp=t0,
        cooldown_seconds=10.0,
    )
    assert cr_run1 is True and ev_run1 is not None

    # Inside cooldown -> suppressed
    _, cr_run_dup = svc.create_validated_incident(
        db,
        camera=cam,
        violation_type="running",
        severity="warning",
        description="Confirmed running duplicate",
        source_type="unsafe_activity_monitor",
        track_id=3,
        timestamp=t0 + timedelta(seconds=4),
        cooldown_seconds=10.0,
    )
    assert cr_run_dup is False

    # After cooldown expires -> new incident created!
    _, cr_run_after = svc.create_validated_incident(
        db,
        camera=cam,
        violation_type="running",
        severity="warning",
        description="Confirmed running after cooldown",
        source_type="unsafe_activity_monitor",
        track_id=3,
        timestamp=t0 + timedelta(seconds=15),
        cooldown_seconds=10.0,
    )
    assert cr_run_after is True
    db.close()


def test_concurrent_duplicate_requests_create_single_incident(tmp_path) -> None:
    db_file = tmp_path / "concurrent.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as db:
        dept = Department(department_code="DC", department_name="Conc", description="", status="active")
        db.add(dept)
        db.flush()
        zone = Zone(zone_code="ZC", zone_name="ZC", department_id=dept.id, description="", zone_type="general", zone_configuration={})
        db.add(zone)
        db.flush()
        cam = Camera(camera_code="CC", camera_name="CC", department_id=dept.id, zone_id=zone.id, status="online")
        db.add(cam)
        db.commit()
        cam_id = cam.id

    svc = IncidentService()

    def worker_fn(_: int) -> bool:
        with SessionLocal() as s:
            c = s.get(Camera, cam_id)
            assert c is not None
            _, created = svc.create_validated_incident(
                s,
                camera=c,
                violation_type="running",
                severity="warning",
                description="Concurrent test",
                source_type="unsafe_activity_monitor",
                track_id=99,
                cooldown_seconds=30.0,
            )
            return created

    with ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(worker_fn, range(5)))

    assert sum(1 for r in results if r) == 1
    engine.dispose()


def test_incidents_and_alerts_workflow_api(client: TestClient) -> None:
    # Seeded incidents exist
    inc_list = client.get("/api/incidents").json()
    assert inc_list["total"] >= 1
    inc_id = inc_list["items"][0]["id"]

    # Detail
    assert client.get(f"/api/incidents/{inc_id}").status_code == 200

    # Acknowledge -> Investigate -> Resolve
    assert client.post(f"/api/incidents/{inc_id}/acknowledge").json()["status"] == "acknowledged"
    assert client.post(f"/api/incidents/{inc_id}/investigate").json()["status"] == "investigating"
    resolved = client.post(f"/api/incidents/{inc_id}/resolve").json()
    assert resolved["status"] == "resolved"
    assert resolved["resolved_at"] is not None
    assert len(resolved["status_history"]) >= 3

    # Dismiss requires reason (>= 3 chars)
    bad_dismiss = client.post(f"/api/incidents/{inc_id}/dismiss", json={"reason": "no"})
    assert bad_dismiss.status_code == 422
    ok_dismiss = client.post(f"/api/incidents/{inc_id}/dismiss", json={"reason": "Verified false alarm"})
    assert ok_dismiss.status_code == 200
    assert ok_dismiss.json()["status"] == "dismissed"
    assert ok_dismiss.json()["dismissal_reason"] == "Verified false alarm"

    # Statistics endpoint
    stats = client.get("/api/incidents/statistics").json()
    assert stats["total_incidents"] >= 1
    assert stats["dismissed_incidents"] >= 1

    # Alert unread count, mark read, read-all, acknowledge
    uc = client.get("/api/alerts/unread-count").json()
    assert "unread_count" in uc
    alerts = client.get("/api/alerts").json()
    assert len(alerts) >= 1
    aid = alerts[0]["id"]
    assert client.post(f"/api/alerts/{aid}/read").json()["is_read"] is True
    assert client.post(f"/api/alerts/{aid}/acknowledge").json()["acknowledged"] is True
    assert client.post("/api/alerts/read-all").status_code == 200
    assert client.get("/api/alerts/unread-count").json()["unread_count"] == 0
