from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.seed import seed_database
from app.database.session import Base


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_seed_is_idempotent(test_db_path: Path) -> None:
    engine = create_engine(f"sqlite:///{test_db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        first = seed_database(db)
        second = seed_database(db)
    engine.dispose()
    assert first["departments"] == 4
    assert all(count == 0 for count in second.values())


def test_department_crud_and_duplicate_conflict(client: TestClient) -> None:
    list_res = client.get("/api/departments")
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 4

    create_res = client.post(
        "/api/departments",
        json={
            "department_code": "DEPT-99",
            "department_name": "Packaging",
            "description": "End-of-line carton sealing",
            "status": "active",
        },
    )
    assert create_res.status_code == 201
    dept_id = create_res.json()["id"]

    # Duplicate code rejected
    dup_res = client.post(
        "/api/departments",
        json={
            "department_code": "DEPT-99",
            "department_name": "Packaging Duplicate",
            "description": "",
            "status": "active",
        },
    )
    assert dup_res.status_code == 409

    update_res = client.put(
        f"/api/departments/{dept_id}",
        json={"description": "Updated packaging description"},
    )
    assert update_res.status_code == 200
    assert update_res.json()["description"] == "Updated packaging description"

    del_res = client.delete(f"/api/departments/{dept_id}")
    assert del_res.status_code == 204


def test_zone_and_camera_crud_and_hierarchy_validation(client: TestClient) -> None:
    depts = client.get("/api/departments").json()["items"]
    prod = next(d for d in depts if d["department_name"] == "Production")
    weld = next(d for d in depts if d["department_name"] == "Welding")

    # Create zone in Production
    z_res = client.post(
        "/api/zones",
        json={
            "zone_code": "ZN-P99",
            "zone_name": "Production Zone Test",
            "department_id": prod["id"],
            "description": "Temporary test zone",
            "zone_type": "machinery",
            "zone_configuration": {"warning_radius_m": 2.2, "critical_radius_m": 1.1},
        },
    )
    assert z_res.status_code == 201
    zone_id = z_res.json()["id"]

    # Invalid department/zone mismatch MUST be rejected
    bad_cam = client.post(
        "/api/cameras",
        json={
            "camera_code": "CAM-BAD",
            "camera_name": "Mismatched Cam",
            "department_id": weld["id"],
            "zone_id": zone_id,
            "camera_type": "placeholder",
            "camera_source": "unconnected://bad",
            "status": "offline",
        },
    )
    assert bad_cam.status_code == 400

    # Valid camera in Production Zone Test
    cam_res = client.post(
        "/api/cameras",
        json={
            "camera_code": "CAM-99",
            "camera_name": "Test Cam 99",
            "department_id": prod["id"],
            "zone_id": zone_id,
            "camera_type": "placeholder",
            "camera_source": "unconnected://99",
            "status": "maintenance",
        },
    )
    assert cam_res.status_code == 201
    cam_id = cam_res.json()["id"]

    # Filter by department and status
    filtered = client.get(f"/api/cameras?department_id={prod['id']}&status=maintenance").json()
    assert any(c["id"] == cam_id for c in filtered["items"])

    # Filter by zone
    by_zone = client.get(f"/api/cameras?zone_id={zone_id}").json()
    assert by_zone["total"] == 1

    # Update & delete camera then zone
    upd = client.put(f"/api/cameras/{cam_id}", json={"status": "online"})
    assert upd.status_code == 200
    assert upd.json()["status"] == "online"

    assert client.delete(f"/api/cameras/{cam_id}").status_code == 204
    assert client.delete(f"/api/zones/{zone_id}").status_code == 204


def test_worker_crud_and_task_assignment(client: TestClient) -> None:
    depts = client.get("/api/departments").json()["items"]
    prod = next(d for d in depts if d["department_name"] == "Production")
    weld = next(d for d in depts if d["department_name"] == "Welding")
    prod_zone = client.get(f"/api/zones?department_id={prod['id']}").json()["items"][0]

    t_res = client.post(
        "/api/tasks",
        json={
            "task_name": "Fixture Calibration",
            "description": "Calibrate fixture alignment",
            "department_id": prod["id"],
            "status": "active",
        },
    )
    assert t_res.status_code == 201
    task_id = t_res.json()["id"]

    # Reject worker assigned to Welding dept with Production zone
    bad_w = client.post(
        "/api/workers",
        json={
            "worker_code": "WRK-BAD",
            "name": "Invalid Worker",
            "department_id": weld["id"],
            "zone_id": prod_zone["id"],
            "task_id": None,
            "verification_status": "pending",
        },
    )
    assert bad_w.status_code == 400

    # Create valid worker with task
    w_res = client.post(
        "/api/workers",
        json={
            "worker_code": "WRK-9001",
            "name": "Test Operator",
            "department_id": prod["id"],
            "zone_id": prod_zone["id"],
            "task_id": task_id,
            "verification_status": "verified",
        },
    )
    assert w_res.status_code == 201
    worker_id = w_res.json()["id"]
    assert w_res.json()["task_name"] == "Fixture Calibration"
    assert w_res.json()["qr_token"].startswith("QR-SG-")

    # Update & delete
    upd = client.put(f"/api/workers/{worker_id}", json={"name": "Test Operator Updated"})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Test Operator Updated"

    assert client.delete(f"/api/workers/{worker_id}").status_code == 204
    assert client.delete(f"/api/tasks/{task_id}").status_code == 204


def test_events_alerts_rules_ppe_and_dashboard_stats(client: TestClient) -> None:
    rules = client.get("/api/safety-rules")
    assert rules.status_code == 200
    first_rule = rules.json()[0]
    upd_rule = client.put(
        f"/api/safety-rules/{first_rule['id']}",
        json={"deduction_points": 12},
    )
    assert upd_rule.status_code == 200
    assert upd_rule.json()["deduction_points"] == 12

    ppe = client.get("/api/ppe-requirements")
    assert ppe.status_code == 200
    assert len(ppe.json()) > 0

    depts = client.get("/api/departments").json()["items"]
    prod = next(d for d in depts if d["department_name"] == "Production")
    prod_zone = client.get(f"/api/zones?department_id={prod['id']}").json()["items"][0]

    ev_res = client.post(
        "/api/events",
        json={
            "department_id": prod["id"],
            "zone_id": prod_zone["id"],
            "violation_type": "missing_vest",
            "severity": "warning",
            "description": "Pytest created warning event",
            "source_type": "pytest",
        },
    )
    assert ev_res.status_code == 201
    ev_id = ev_res.json()["id"]

    # Resolve event
    res_ev = client.put(f"/api/events/{ev_id}", json={"status": "resolved"})
    assert res_ev.status_code == 200
    assert res_ev.json()["resolved_at"] is not None

    # Acknowledge an alert
    alerts = client.get("/api/alerts?acknowledged=false").json()
    assert len(alerts) > 0
    ack_res = client.put(f"/api/alerts/{alerts[0]['id']}/acknowledge")
    assert ack_res.status_code == 200
    assert ack_res.json()["acknowledged"] is True

    # Dashboard stats
    stats = client.get("/api/dashboard/stats").json()
    assert stats["total_departments"] == 4
    assert stats["total_cameras"] == 11
    assert stats["data_source"] == "sqlite_database"

    dept_stats = client.get("/api/dashboard/department-stats").json()
    assert len(dept_stats) == 4

    cam_stats = client.get("/api/dashboard/camera-stats").json()
    assert cam_stats["total_cameras"] == 11
    assert cam_stats["online_cameras"] + cam_stats["offline_cameras"] + cam_stats["maintenance_cameras"] == 11
