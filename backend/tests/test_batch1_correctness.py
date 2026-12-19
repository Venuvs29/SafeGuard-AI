"""Regression tests for Batch 1: correctness, isolation, FK, and deduplication."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.entities import Alert, Camera, Department, SafetyEvent, SafetyZonePolygon, Worker, Zone
from app.services.camera_service import camera_manager
from app.services.incident_service import IncidentService
from app.services.safety_service import compute_score_from_events, highest_status


def _make_file_db(db_path: Path):
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        dept = Department(department_code="DB1", department_name="Batch1 Dept", description="", status="active")
        db.add(dept)
        db.flush()
        zone = Zone(
            zone_code="ZB1",
            zone_name="Batch1 Zone",
            department_id=dept.id,
            description="",
            zone_type="machinery",
            zone_configuration={},
        )
        db.add(zone)
        db.flush()
        cam = Camera(
            camera_code="CAM-B1",
            camera_name="Batch1 Cam",
            department_id=dept.id,
            zone_id=zone.id,
            status="online",
        )
        db.add(cam)
        db.commit()
        ids = (dept.id, zone.id, cam.id)
    return engine, SessionLocal, ids


def test_camera_manager_blocks_live_production_db_in_tests() -> None:
    assert camera_manager._session_factory is None
    with pytest.raises(RuntimeError, match="production SQLite SessionLocal"):
        camera_manager.stop_session(999999)


def test_events_api_accepts_all_incident_statuses(client: TestClient) -> None:
    depts = client.get("/api/departments").json()["items"]
    prod = depts[0]
    zone = client.get(f"/api/zones?department_id={prod['id']}").json()["items"][0]

    # Create via POST /api/events with investigating and dismissed
    ev_inv = client.post(
        "/api/events",
        json={
            "department_id": prod["id"],
            "zone_id": zone["id"],
            "violation_type": "running",
            "severity": "warning",
            "description": "Investigating event test",
            "status": "investigating",
            "source_type": "pytest",
        },
    )
    assert ev_inv.status_code == 201
    assert ev_inv.json()["status"] == "investigating"
    assert ev_inv.json()["resolved_at"] is None

    # Create open, then move through incident workflow to investigating and dismissed
    ev_open = client.post(
        "/api/events",
        json={
            "department_id": prod["id"],
            "zone_id": zone["id"],
            "violation_type": "missing_helmet",
            "severity": "critical",
            "description": "Dismiss workflow event test",
            "status": "open",
            "source_type": "pytest",
        },
    )
    assert ev_open.status_code == 201
    open_id = ev_open.json()["id"]

    assert client.post(f"/api/incidents/{open_id}/investigate").status_code == 200
    assert client.post(f"/api/incidents/{open_id}/dismiss", json={"reason": "False alarm"}).status_code == 200

    # GET /api/events MUST NOT return HTTP 500 for investigating or dismissed rows
    all_events = client.get("/api/events")
    assert all_events.status_code == 200
    statuses = {item["status"] for item in all_events.json()["items"]}
    assert {"investigating", "dismissed"}.issubset(statuses)

    inv_only = client.get("/api/events?status=investigating")
    assert inv_only.status_code == 200
    assert any(item["id"] == ev_inv.json()["id"] for item in inv_only.json()["items"])

    dis_only = client.get("/api/events?status=dismissed")
    assert dis_only.status_code == 200
    assert any(item["id"] == open_id for item in dis_only.json()["items"])

    # PUT /api/events/{id} supports dismissed & sets resolved_at, then investigating clears it
    put_dis = client.put(f"/api/events/{ev_inv.json()['id']}", json={"status": "dismissed"})
    assert put_dis.status_code == 200
    assert put_dis.json()["resolved_at"] is not None

    put_inv = client.put(f"/api/events/{ev_inv.json()['id']}", json={"status": "investigating"})
    assert put_inv.status_code == 200
    assert put_inv.json()["resolved_at"] is None


def test_dismissed_incidents_excluded_from_active_counts_and_scores(client: TestClient) -> None:
    # Create clean isolated department/zone/camera/worker
    dept = client.post(
        "/api/departments",
        json={
            "department_code": "D-DIS",
            "department_name": "Dismiss Test Dept",
            "description": "",
            "status": "active",
        },
    ).json()
    zone = client.post(
        "/api/zones",
        json={
            "zone_code": "Z-DIS",
            "zone_name": "Dismiss Test Zone",
            "department_id": dept["id"],
            "description": "",
            "zone_type": "general",
            "zone_configuration": {},
        },
    ).json()
    cam = client.post(
        "/api/cameras",
        json={
            "camera_code": "CAM-DIS",
            "camera_name": "Dismiss Test Cam",
            "department_id": dept["id"],
            "zone_id": zone["id"],
            "camera_type": "placeholder",
            "camera_source": "unconnected://dis",
            "status": "online",
        },
    ).json()
    worker = client.post(
        "/api/workers",
        json={
            "worker_code": "WRK-DIS",
            "name": "Dismiss Test Worker",
            "department_id": dept["id"],
            "zone_id": zone["id"],
            "task_id": None,
            "verification_status": "verified",
        },
    ).json()

    baseline_dash = client.get("/api/dashboard/stats").json()

    ev1 = client.post(
        "/api/events",
        json={
            "department_id": dept["id"],
            "zone_id": zone["id"],
            "camera_id": cam["id"],
            "worker_id": worker["id"],
            "violation_type": "missing_helmet",
            "severity": "critical",
            "description": "Will be dismissed",
            "status": "open",
            "source_type": "pytest",
        },
    ).json()
    ev2 = client.post(
        "/api/events",
        json={
            "department_id": dept["id"],
            "zone_id": zone["id"],
            "camera_id": cam["id"],
            "worker_id": worker["id"],
            "violation_type": "running",
            "severity": "warning",
            "description": "Will be resolved",
            "status": "open",
            "source_type": "pytest",
        },
    ).json()

    # While open, dept/zone/cam/worker reflect active incidents
    d_open = next(d for d in client.get("/api/dashboard/department-stats").json() if d["department_id"] == dept["id"])
    assert d_open["open_events"] == 2
    assert d_open["safety_score"] < 100
    assert d_open["safety_status"] == "critical"

    # Dismiss ev1 and resolve ev2
    assert client.post(f"/api/incidents/{ev1['id']}/dismiss", json={"reason": "False positive"}).status_code == 200
    assert client.post(f"/api/incidents/{ev2['id']}/resolve").status_code == 200

    # Dashboard global stats: active unchanged vs baseline, resolved & dismissed tracked separately
    after_dash = client.get("/api/dashboard/stats").json()
    assert after_dash["active_incidents"] == baseline_dash["active_incidents"]
    assert after_dash["resolved_incidents"] == baseline_dash["resolved_incidents"] + 1
    assert after_dash["dismissed_incidents"] == baseline_dash["dismissed_incidents"] + 1
    assert after_dash["safety_score"] == baseline_dash["safety_score"]

    # Department stats endpoint
    d_after = next(d for d in client.get("/api/dashboard/department-stats").json() if d["department_id"] == dept["id"])
    assert d_after["total_events"] == 2
    assert d_after["open_events"] == 0
    assert d_after["resolved_events"] == 1
    assert d_after["dismissed_events"] == 1
    assert d_after["safety_score"] == 100
    assert d_after["safety_status"] == "safe"

    # Departments, Zones, Cameras, Workers endpoints all exclude dismissed
    dept_row = next(d for d in client.get("/api/departments").json()["items"] if d["id"] == dept["id"])
    assert dept_row["open_event_count"] == 0
    assert dept_row["safety_score"] == 100
    assert dept_row["safety_status"] == "safe"

    zone_row = next(z for z in client.get(f"/api/zones?department_id={dept['id']}").json()["items"] if z["id"] == zone["id"])
    assert zone_row["safety_status"] == "safe"

    cam_row = next(c for c in client.get(f"/api/cameras?department_id={dept['id']}").json()["items"] if c["id"] == cam["id"])
    assert cam_row["safety_status"] == "safe"

    worker_row = next(w for w in client.get(f"/api/workers?department_id={dept['id']}").json()["items"] if w["id"] == worker["id"])
    assert worker_row["safety_score"] == 100
    assert worker_row["safety_status"] == "safe"

    # Pure helper defensive guard against mixed lists
    dismissed_ev = SafetyEvent(
        department_id=dept["id"],
        zone_id=zone["id"],
        violation_type="missing_helmet",
        severity="emergency",
        description="dismissed",
        status="dismissed",
    )
    assert compute_score_from_events([dismissed_ev], {}) == 100
    assert highest_status([dismissed_ev]) == "safe"


def test_source_dedup_key_unique_constraint_and_historical_repeats(tmp_path: Path) -> None:
    engine, SessionLocal, (dept_id, zone_id, cam_id) = _make_file_db(tmp_path / "dedup.db")

    # 1. Partial unique index rejects duplicate src:* keys even bypassing IncidentService
    with SessionLocal() as db:
        db.add(
            SafetyEvent(
                department_id=dept_id,
                zone_id=zone_id,
                camera_id=cam_id,
                violation_type="running",
                severity="warning",
                description="First exact source event",
                status="open",
                source_type="test",
                dedup_key="src:act:42",
            )
        )
        db.commit()

    with SessionLocal() as db:
        db.add(
            SafetyEvent(
                department_id=dept_id,
                zone_id=zone_id,
                camera_id=cam_id,
                violation_type="running",
                severity="warning",
                description="Duplicate exact source event",
                status="open",
                source_type="test",
                dedup_key="src:act:42",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 2. Non-src:* dedup_key MUST allow multiple historical events (post-cooldown repeats)
    with SessionLocal() as db:
        for i in range(2):
            db.add(
                SafetyEvent(
                    department_id=dept_id,
                    zone_id=zone_id,
                    camera_id=cam_id,
                    violation_type="running",
                    severity="warning",
                    description=f"Historical repeat {i}",
                    status="open",
                    source_type="test",
                    dedup_key="cam:1|sz:0|trk:7|type:running",
                )
            )
        db.commit()
        repeats = db.scalars(
            select(SafetyEvent).where(SafetyEvent.dedup_key == "cam:1|sz:0|trk:7|type:running")
        ).all()
        assert len(repeats) == 2

    # 3. Separate IncidentService instances racing on same source_event_key create exactly 1 row
    def race_worker(_: int) -> tuple[int | None, bool]:
        local_svc = IncidentService()  # Separate lock to exercise DB-level IntegrityError handling
        with SessionLocal() as s:
            cam = s.get(Camera, cam_id)
            assert cam is not None
            ev, created = local_svc.create_validated_incident(
                s,
                camera=cam,
                violation_type="mobile_phone_usage",
                severity="warning",
                description="Concurrent source event",
                source_type="unsafe_activity_monitor",
                source_event_key="act:race-999",
                cooldown_seconds=0.0,
            )
            return (ev.id if ev else None), created

    with ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(race_worker, range(5)))

    assert sum(1 for _, created in results if created) == 1
    ids = {ev_id for ev_id, _ in results}
    assert len(ids) == 1 and None not in ids

    with SessionLocal() as db:
        rows = db.scalars(select(SafetyEvent).where(SafetyEvent.dedup_key == "src:act:race-999")).all()
        assert len(rows) == 1
        alerts = db.scalars(select(Alert).where(Alert.event_id == rows[0].id)).all()
        assert len(alerts) == 1

    engine.dispose()


def test_safety_zone_fk_on_delete_set_null(tmp_path: Path) -> None:
    engine, SessionLocal, (dept_id, zone_id, cam_id) = _make_file_db(tmp_path / "fk.db")
    with SessionLocal() as db:
        sz = SafetyZonePolygon(
            name="Temp Zone",
            description="",
            zone_type="restricted",
            severity="critical",
            department_id=dept_id,
            location_zone_id=zone_id,
            camera_id=cam_id,
            polygon_points=[{"x": 0.1, "y": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.9, "y": 0.9}],
            active=True,
        )
        db.add(sz)
        db.flush()
        ev = SafetyEvent(
            department_id=dept_id,
            zone_id=zone_id,
            camera_id=cam_id,
            safety_zone_id=sz.id,
            violation_type="restricted_zone_entry",
            severity="critical",
            description="FK test",
            status="open",
            source_type="safety_zone_monitor",
        )
        db.add(ev)
        db.commit()
        ev_id = ev.id
        sz_id = sz.id

    with SessionLocal() as db:
        sz = db.get(SafetyZonePolygon, sz_id)
        assert sz is not None
        db.delete(sz)
        db.commit()

    with SessionLocal() as db:
        ev = db.get(SafetyEvent, ev_id)
        assert ev is not None
        assert ev.safety_zone_id is None

    engine.dispose()
