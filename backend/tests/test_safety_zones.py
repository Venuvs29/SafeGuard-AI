"""Automated tests for Step 4.3: Real-Time Safety Zone Monitoring."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.entities import Camera, Department, SafetyEvent, SafetyZonePolygon, Zone
from app.services.zone_monitoring_service import (
    SafetyZoneMonitor,
    person_bottom_center_normalized,
    point_in_polygon,
    validate_polygon_points,
)


def _setup_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()
    dept = Department(department_code="DP1", department_name="Production", description="", status="active")
    db.add(dept)
    db.flush()
    loc_zone = Zone(zone_code="LZ1", zone_name="Bay A", department_id=dept.id, description="", zone_type="machinery", zone_configuration={})
    db.add(loc_zone)
    db.flush()
    cam1 = Camera(camera_code="CM1", camera_name="Cam 1", department_id=dept.id, zone_id=loc_zone.id, status="online")
    cam2 = Camera(camera_code="CM2", camera_name="Cam 2", department_id=dept.id, zone_id=loc_zone.id, status="online")
    db.add_all([cam1, cam2])
    db.commit()
    return db, dept, loc_zone, cam1, cam2


SQUARE_POLY = [
    {"x": 0.2, "y": 0.2},
    {"x": 0.6, "y": 0.2},
    {"x": 0.6, "y": 0.8},
    {"x": 0.2, "y": 0.8},
]


def test_point_in_polygon_geometry() -> None:
    assert point_in_polygon(0.4, 0.5, SQUARE_POLY) is True  # strictly inside
    assert point_in_polygon(0.1, 0.5, SQUARE_POLY) is False  # strictly outside
    assert point_in_polygon(0.9, 0.9, SQUARE_POLY) is False
    assert point_in_polygon(0.2, 0.5, SQUARE_POLY) is True  # on left boundary edge
    assert point_in_polygon(0.6, 0.2, SQUARE_POLY) is True  # on vertex


def test_invalid_polygon_validation() -> None:
    # Fewer than 3 points
    with pytest.raises(ValueError, match="at least 3"):
        validate_polygon_points([{"x": 0.1, "y": 0.1}, {"x": 0.5, "y": 0.5}])

    # Out of [0, 1] range
    with pytest.raises(ValueError, match="normalized"):
        validate_polygon_points([{"x": -0.1, "y": 0.1}, {"x": 0.5, "y": 0.1}, {"x": 0.5, "y": 0.5}])
    with pytest.raises(ValueError, match="normalized"):
        validate_polygon_points([{"x": 0.1, "y": 0.1}, {"x": 1.2, "y": 0.1}, {"x": 0.5, "y": 0.5}])

    # Degenerate collinear line (area == 0)
    with pytest.raises(ValueError, match="collinear|too small"):
        validate_polygon_points([{"x": 0.1, "y": 0.1}, {"x": 0.5, "y": 0.5}, {"x": 0.9, "y": 0.9}])


def test_zone_entry_exit_multi_person_and_duplicate_prevention() -> None:
    db, dept, loc_zone, cam1, cam2 = _setup_db()
    sz_restricted = SafetyZonePolygon(
        name="Press Restricted",
        description="",
        zone_type="restricted",
        severity="critical",
        department_id=dept.id,
        location_zone_id=loc_zone.id,
        camera_id=cam1.id,
        polygon_points=SQUARE_POLY,
        active=True,
    )
    db.add(sz_restricted)
    db.commit()

    monitor = SafetyZoneMonitor()
    # Bottom-center inside square (0.4, 0.5) on 1000x1000 frame
    p1_in = {"track_id": 1, "bounding_box": {"x1": 350, "y1": 200, "x2": 450, "y2": 500}}
    p2_in = {"track_id": 2, "bounding_box": {"x1": 250, "y1": 200, "x2": 350, "y2": 600}}
    p1_out = {"track_id": 1, "bounding_box": {"x1": 750, "y1": 200, "x2": 850, "y2": 500}}

    assert person_bottom_center_normalized(p1_in["bounding_box"], 1000, 1000) == (0.4, 0.5)

    # Frame 1: zero persons -> zero events
    _, occ0, ev0 = monitor.evaluate_frame(db, cam1, "s1", [], 1000, 1000, cooldown_seconds=10.0)
    assert ev0 == []
    assert occ0[sz_restricted.id] == []

    # Frame 2: 2 persons enter -> 2 entry events
    _, occ1, ev1 = monitor.evaluate_frame(db, cam1, "s1", [p1_in, p2_in], 1000, 1000, cooldown_seconds=10.0)
    db.commit()
    assert occ1[sz_restricted.id] == [1, 2]
    assert len(ev1) == 2
    assert all(e["event_type"] == "restricted_zone_entry" for e in ev1)

    # Frame 3: same 2 stay inside -> ZERO duplicate events
    _, occ2, ev2 = monitor.evaluate_frame(db, cam1, "s1", [p1_in, p2_in], 1000, 1000, cooldown_seconds=10.0)
    assert occ2[sz_restricted.id] == [1, 2]
    assert ev2 == []

    # Frame 4: camera isolation — cam2 must NOT trigger cam1's zone
    _, occ_c2, ev_c2 = monitor.evaluate_frame(db, cam2, "s2", [p1_in], 1000, 1000, cooldown_seconds=10.0)
    assert occ_c2 == {}
    assert ev_c2 == []

    # Frame 5: person 1 exits restricted zone -> 1 exit event; person 2 stays
    _, occ3, ev3 = monitor.evaluate_frame(db, cam1, "s1", [p1_out, p2_in], 1000, 1000, cooldown_seconds=10.0)
    db.commit()
    assert occ3[sz_restricted.id] == [2]
    assert len(ev3) == 1
    assert ev3[0]["event_type"] == "restricted_zone_exit"
    assert ev3[0]["track_id"] == 1

    # Frame 6: person 1 re-enters immediately within cooldown -> suppressed!
    _, occ4, ev4 = monitor.evaluate_frame(db, cam1, "s1", [p1_in, p2_in], 1000, 1000, cooldown_seconds=10.0)
    assert occ4[sz_restricted.id] == [1, 2]
    assert ev4 == []

    # Session isolation: switching session_id wipes previous inside state
    monitor.evaluate_frame(db, cam1, "s_new", [p1_in], 1000, 1000, cooldown_seconds=0.0)
    db.commit()
    assert len(monitor.get_zone_occupants(cam1.id, sz_restricted.id)) == 1

    # Confirm DB persistence & nullable worker_id
    saved = db.scalars(select(SafetyEvent).where(SafetyEvent.safety_zone_id == sz_restricted.id)).all()
    assert len(saved) >= 3
    assert all(ev.worker_id is None for ev in saved)
    db.close()


def test_danger_and_warning_zones_and_api_crud(client: TestClient) -> None:
    depts = client.get("/api/departments").json()["items"]
    prod = next(d for d in depts if d["department_name"] == "Production")
    cam = client.get(f"/api/cameras?department_id={prod['id']}").json()["items"][0]

    # Reject invalid polygon (< 3 points)
    bad = client.post(
        "/api/safety-zones",
        json={
            "name": "Bad Zone",
            "zone_type": "danger",
            "severity": "emergency",
            "department_id": prod["id"],
            "camera_id": cam["id"],
            "polygon_points": [{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.9}],
        },
    )
    assert bad.status_code == 400

    # Create valid warning zone
    ok = client.post(
        "/api/safety-zones",
        json={
            "name": "Forklift Buffer",
            "description": "Caution boundary",
            "zone_type": "warning",
            "severity": "warning",
            "department_id": prod["id"],
            "camera_id": cam["id"],
            "polygon_points": SQUARE_POLY,
            "active": True,
        },
    )
    assert ok.status_code == 201
    sz_id = ok.json()["id"]

    # List / detail / occupants / history / status endpoints
    assert any(z["id"] == sz_id for z in client.get("/api/safety-zones").json())
    assert client.get(f"/api/safety-zones/{sz_id}").status_code == 200
    assert client.get(f"/api/safety-zones/{sz_id}/occupants").json()["count"] == 0
    assert isinstance(client.get(f"/api/safety-zones/{sz_id}/history").json(), list)
    assert client.get("/api/safety-zones/status").json()["total_safety_zones"] >= 1

    # Update & soft deactivate & delete
    upd = client.put(f"/api/safety-zones/{sz_id}", json={"zone_type": "danger", "severity": "emergency"})
    assert upd.status_code == 200
    assert upd.json()["zone_type"] == "danger"

    deact = client.delete(f"/api/safety-zones/{sz_id}?deactivate=true")
    assert deact.status_code == 200
    assert deact.json()["deactivated"] is True

    deleted = client.delete(f"/api/safety-zones/{sz_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
