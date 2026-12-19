"""Automated tests for Step 5 – Reports & Analytics Module & Exports."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.session import Base, get_db
from app.models.entities import (
    ActivityDetection,
    Alert,
    Camera,
    Department,
    Detection,
    PpeComplianceRecord,
    SafetyEvent,
    SafetyZonePolygon,
    Zone,
)
from main import create_app


def _make_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSessionLocal


def _seed_analytics_fixture(SessionLocal):
    now = datetime.now(timezone.utc)
    today_dt = now.replace(hour=10, minute=0, second=0, microsecond=0)
    old_dt = today_dt - timedelta(days=45)

    with SessionLocal() as db:
        d1 = Department(department_code="PRD", department_name="Production", status="active")
        d2 = Department(department_code="WLD", department_name="Welding", status="active")
        db.add_all([d1, d2])
        db.flush()

        z1 = Zone(zone_code="PZ-A", zone_name="Production Zone A", department_id=d1.id, zone_type="restricted")
        z2 = Zone(zone_code="WZ-A", zone_name="Welding Zone A", department_id=d2.id, zone_type="danger")
        db.add_all([z1, z2])
        db.flush()

        c1 = Camera(camera_code="CAM-01", camera_name="Prod Cam 1", department_id=d1.id, zone_id=z1.id, status="online")
        c2 = Camera(camera_code="CAM-02", camera_name="Weld Cam 2", department_id=d2.id, zone_id=z2.id, status="offline")
        db.add_all([c1, c2])
        db.flush()

        sz1 = SafetyZonePolygon(
            name="Press Restricted Area",
            zone_type="restricted",
            severity="critical",
            department_id=d1.id,
            location_zone_id=z1.id,
            camera_id=c1.id,
            polygon_points=[{"x": 0.1, "y": 0.1}, {"x": 0.6, "y": 0.1}, {"x": 0.6, "y": 0.6}],
            active=True,
        )
        sz2 = SafetyZonePolygon(
            name="Weld Spark Danger Zone",
            zone_type="danger",
            severity="emergency",
            department_id=d2.id,
            location_zone_id=z2.id,
            camera_id=c2.id,
            polygon_points=[{"x": 0.2, "y": 0.2}, {"x": 0.8, "y": 0.2}, {"x": 0.8, "y": 0.8}],
            active=True,
        )
        db.add_all([sz1, sz2])
        db.flush()

        # Incident 1: open restricted zone entry (today, critical)
        ev1 = SafetyEvent(
            camera_id=c1.id,
            department_id=d1.id,
            zone_id=z1.id,
            safety_zone_id=sz1.id,
            track_id=11,
            title="Restricted Zone Entry",
            category="safety_zone",
            violation_type="restricted_zone_entry",
            severity="critical",
            description="Track 11 entered restricted area",
            status="open",
            source_type="safety_zone_monitor",
            created_at=today_dt,
        )
        # Incident 2: resolved danger zone entry (today, 120s ack, 600s resolution)
        ev2 = SafetyEvent(
            camera_id=c2.id,
            department_id=d2.id,
            zone_id=z2.id,
            safety_zone_id=sz2.id,
            track_id=22,
            title="Danger Zone Entry",
            category="safety_zone",
            violation_type="danger_zone_entry",
            severity="emergency",
            description="Track 22 entered danger zone",
            status="resolved",
            source_type="safety_zone_monitor",
            created_at=today_dt - timedelta(minutes=20),
            acknowledged_at=today_dt - timedelta(minutes=18),  # 120s
            resolved_at=today_dt - timedelta(minutes=10),  # 600s
        )
        # Incident 3: dismissed incident — MUST be excluded from resolved totals & resolution time!
        ev3 = SafetyEvent(
            camera_id=c1.id,
            department_id=d1.id,
            zone_id=z1.id,
            safety_zone_id=sz1.id,
            track_id=11,
            title="Warning Zone Entry (False Alarm)",
            category="safety_zone",
            violation_type="warning_zone_entry",
            severity="warning",
            description="Dismissed warning event",
            status="dismissed",
            dismissal_reason="Operator authorized maintenance",
            source_type="safety_zone_monitor",
            created_at=today_dt - timedelta(hours=1),
            resolved_at=today_dt - timedelta(minutes=5),  # should NOT be counted in resolved timing
        )
        # Incident 4: restricted zone exit (today)
        ev4 = SafetyEvent(
            camera_id=c1.id,
            department_id=d1.id,
            zone_id=z1.id,
            safety_zone_id=sz1.id,
            track_id=11,
            title="Restricted Zone Exit",
            category="safety_zone",
            violation_type="restricted_zone_exit",
            severity="warning",
            description="Track 11 exited restricted area",
            status="resolved",
            source_type="safety_zone_monitor",
            created_at=today_dt - timedelta(minutes=30),
            acknowledged_at=today_dt - timedelta(minutes=29),  # 60s
            resolved_at=today_dt - timedelta(minutes=25),  # 300s
        )
        # Incident 5: old incident (45 days ago, excluded from 30d window, included in 90d)
        ev5 = SafetyEvent(
            camera_id=c2.id,
            department_id=d2.id,
            zone_id=z2.id,
            safety_zone_id=sz2.id,
            title="Old Incident",
            category="safety_zone",
            violation_type="danger_zone_entry",
            severity="critical",
            description="45 days ago",
            status="open",
            source_type="safety_zone_monitor",
            created_at=old_dt,
        )
        db.add_all([ev1, ev2, ev3, ev4, ev5])
        db.flush()

        # Linked alerts (separate table from incidents!)
        db.add_all(
            [
                Alert(event_id=ev1.id, title="A1", message="m1", alert_type="critical", is_read=False, acknowledged=False, created_at=today_dt),
                Alert(event_id=ev2.id, title="A2", message="m2", alert_type="emergency", is_read=True, acknowledged=True, created_at=today_dt),
            ]
        )

        # Raw AI detections (separate from incidents & alerts)
        db.add_all(
            [
                Detection(camera_id=c1.id, class_name="person", confidence=0.91, bounding_box={}, detected_at=today_dt),
                Detection(camera_id=c1.id, class_name="cell phone", confidence=0.82, bounding_box={}, detected_at=today_dt),
                Detection(camera_id=c2.id, class_name="person", confidence=0.88, bounding_box={}, detected_at=today_dt),
            ]
        )

        # Activity detections (confirmed + suspected)
        db.add_all(
            [
                ActivityDetection(
                    camera_id=c1.id,
                    department_id=d1.id,
                    zone_id=z1.id,
                    track_id=11,
                    activity_type="mobile_phone_usage",
                    severity="warning",
                    confidence=0.85,
                    verification_status="detected",
                    detected_at=today_dt,
                ),
                ActivityDetection(
                    camera_id=c1.id,
                    department_id=d1.id,
                    zone_id=z1.id,
                    track_id=12,
                    activity_type="mobile_phone_usage",
                    severity="warning",
                    confidence=0.61,
                    verification_status="suspected",
                    detected_at=today_dt,
                ),
                ActivityDetection(
                    camera_id=c2.id,
                    department_id=d2.id,
                    zone_id=z2.id,
                    track_id=22,
                    activity_type="running",
                    severity="critical",
                    confidence=0.79,
                    verification_status="detected",
                    detected_at=today_dt,
                ),
            ]
        )

        db.commit()
        return {"d1": d1.id, "d2": d2.id, "c1": c1.id, "c2": c2.id, "today": today_dt, "old": old_dt}


def test_overview_date_ranges_and_separation_of_entities():
    client, SessionLocal = _make_test_client()
    ids = _seed_analytics_fixture(SessionLocal)

    res = client.get("/api/analytics/overview?range=30d")
    assert res.status_code == 200
    body = res.json()

    # Incidents counted strictly once (ev1..ev4 in 30d; ev5 is 45 days ago)
    assert body["incidents"]["total"] == 4
    assert body["incidents"]["open"] == 1
    assert body["incidents"]["resolved"] == 2  # ev2 + ev4 (ev3 dismissed excluded!)
    assert body["incidents"]["dismissed"] == 1
    assert body["incidents"]["critical_active"] == 1  # ev1 only

    # Safety-zone violation breakdown (entries only)
    assert body["safety_zones"]["restricted_entries"] == 1
    assert body["safety_zones"]["danger_entries"] == 1
    assert body["safety_zones"]["warning_entries"] == 1
    assert body["safety_zones"]["total_violations"] == 3
    assert body["safety_zones"]["exits"] == 1

    # Detections & Alerts strictly separated from Incidents
    assert body["detections"]["total_ai_detections"] == 3
    assert body["detections"]["total_activity_detections"] == 3
    assert body["detections"]["confirmed_activity_detections"] == 2
    assert body["detections"]["suspected_activity_detections"] == 1
    assert body["alerts"]["total"] == 2
    assert body["alerts"]["unread"] == 1

    # Cameras
    assert body["cameras"]["total"] == 2
    assert body["cameras"]["active_online"] == 1

    # 90d window includes ev5 (45 days ago)
    res90 = client.get("/api/analytics/overview?range=90d")
    assert res90.status_code == 200
    assert res90.json()["incidents"]["total"] == 5

    # Custom date range capturing only old incident
    old_day = ids["old"].date().isoformat()
    res_custom = client.get(f"/api/analytics/overview?start_date={old_day}&end_date={old_day}")
    assert res_custom.status_code == 200
    assert res_custom.json()["incidents"]["total"] == 1
    assert res_custom.json()["date_range"]["preset"] == "custom"

    # Trends fill full 7-day range
    tr = client.get("/api/analytics/trends?range=7d")
    assert tr.status_code == 200
    assert len(tr.json()["series"]) == 7


def test_departments_zones_activities_and_incident_timing():
    client, SessionLocal = _make_test_client()
    ids = _seed_analytics_fixture(SessionLocal)

    # Department aggregation
    dres = client.get("/api/analytics/departments?range=30d")
    assert dres.status_code == 200
    dmap = {item["department_name"]: item for item in dres.json()["items"]}
    assert dmap["Production"]["total_incidents"] == 3
    assert dmap["Production"]["resolved_incidents"] == 1
    assert dmap["Production"]["dismissed_incidents"] == 1
    assert dmap["Production"]["safety_zone_violations"] == 2
    assert dmap["Production"]["unsafe_activity_detections"] == 2
    assert dmap["Production"]["ppe_compliance_pct"] is None
    assert dmap["Welding"]["total_incidents"] == 1
    assert dmap["Welding"]["resolved_incidents"] == 1

    # Safety-zone analytics + zone_type filter
    zres = client.get("/api/analytics/safety-zones?range=30d&zone_type=restricted")
    assert zres.status_code == 200
    zbody = zres.json()
    assert len(zbody["zones"]) == 1
    assert zbody["zones"][0]["entry_events"] == 2  # ev1 (restricted) + ev3 (warning on same sz1)
    assert zbody["zones"][0]["exit_events"] == 1
    assert zbody["zones"][0]["total_violations"] == 2
    assert zbody["incident_history"]["total"] == 3  # ev1 + ev3 + ev4 on sz1

    # Activity analytics (no unavailable activities counted as detected)
    ares = client.get("/api/analytics/activities?range=30d")
    assert ares.status_code == 200
    abody = ares.json()
    sup = {a["activity_type"]: a for a in abody["supported_activities"]}
    assert sup["mobile_phone_usage"]["total_detections"] == 2
    assert sup["mobile_phone_usage"]["confirmed_detections"] == 1
    assert sup["mobile_phone_usage"]["suspected_detections"] == 1
    assert sup["running"]["total_detections"] == 1
    assert sup["running"]["confirmed_detections"] == 1
    unavail_types = {u["activity_type"] for u in abody["unavailable_activities"]}
    assert "fall_detection" in unavail_types

    # Incident analytics & timing (dismissed excluded!)
    ires = client.get("/api/analytics/incidents?range=30d")
    assert ires.status_code == 200
    ibody = ires.json()
    assert ibody["total_incidents"] == 4
    assert ibody["resolved_incidents"] == 2
    assert ibody["dismissed_incidents"] == 1
    assert ibody["timing"]["acknowledged_sample_count"] == 2
    assert ibody["timing"]["avg_acknowledgement_seconds"] == 90.0  # (120 + 60) / 2
    assert ibody["timing"]["resolved_sample_count"] == 2
    assert ibody["timing"]["avg_resolution_seconds"] == 450.0  # (600 + 300) / 2

    # Filtered by camera
    cres = client.get(f"/api/analytics/incidents?range=30d&camera_id={ids['c2']}")
    assert cres.status_code == 200
    assert cres.json()["total_incidents"] == 1


def test_ppe_analytics_honest_unavailable_and_real_calculations():
    client, SessionLocal = _make_test_client()
    ids = _seed_analytics_fixture(SessionLocal)

    # No PPE records -> must NOT fabricate compliance percentages
    res_empty = client.get("/api/analytics/ppe?range=30d")
    assert res_empty.status_code == 200
    ebody = res_empty.json()
    assert ebody["has_data"] is False
    assert ebody["helmet_compliance_pct"] is None
    assert ebody["safety_vest_compliance_pct"] is None
    assert ebody["overall_compliance_pct"] is None
    assert ebody["by_department"] == []

    # Persist real PPE evaluation rows (2 compliant, 1 non-compliant, 1 uncertain)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add_all(
            [
                PpeComplianceRecord(camera_id=ids["c1"], helmet_status="detected", safety_vest_status="detected", overall_status="compliant", evaluated_at=now),
                PpeComplianceRecord(camera_id=ids["c1"], helmet_status="detected", safety_vest_status="not_detected", overall_status="non_compliant", evaluated_at=now),
                PpeComplianceRecord(camera_id=ids["c2"], helmet_status="detected", safety_vest_status="detected", overall_status="compliant", evaluated_at=now),
                PpeComplianceRecord(camera_id=ids["c1"], helmet_status="uncertain", safety_vest_status="uncertain", overall_status="uncertain", evaluated_at=now),
                PpeComplianceRecord(camera_id=ids["c1"], helmet_status="unavailable", safety_vest_status="unavailable", overall_status="unavailable", evaluated_at=now),
            ]
        )
        db.commit()

    res_data = client.get("/api/analytics/ppe?range=30d")
    assert res_data.status_code == 200
    pbody = res_data.json()
    assert pbody["has_data"] is True
    assert pbody["total_evaluations"] == 4  # excludes unavailable row
    assert pbody["helmet_compliance_pct"] == 100.0  # 3 detected / (3+0)
    assert pbody["safety_vest_compliance_pct"] == 66.7  # 2 detected / (2+1)
    assert pbody["overall_compliance_pct"] == 66.7  # 2 compliant / (2+1)
    assert len(pbody["by_department"]) == 2
    assert len(pbody["by_camera"]) == 2


def test_exports_csv_xlsx_pdf_and_validation_errors():
    client, SessionLocal = _make_test_client()
    ids = _seed_analytics_fixture(SessionLocal)

    # CSV export
    csv_res = client.get(f"/api/analytics/export?format=csv&section=overview&range=30d&department_id={ids['d1']}")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    csv_text = csv_res.content.decode("utf-8-sig")
    assert "Worker Safety AI" in csv_text
    assert "Total Incidents,3" in csv_text
    assert "Production" in csv_text

    # Excel export (.xlsx)
    xlsx_res = client.get("/api/analytics/export?format=xlsx&section=overview&range=30d")
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    assert "Summary" in wb.sheetnames
    assert "Departments" in wb.sheetnames
    assert "Incidents" in wb.sheetnames

    # PDF export (.pdf)
    pdf_res = client.get("/api/analytics/export?format=pdf&section=overview&range=30d")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")
    assert len(pdf_res.content) > 1000

    # Empty date range export succeeds gracefully
    empty_csv = client.get("/api/analytics/export?format=csv&section=incidents&start_date=2020-01-01&end_date=2020-01-02")
    assert empty_csv.status_code == 200
    assert "No records found" in empty_csv.content.decode("utf-8-sig")

    # Invalid parameters rejected with 400
    assert client.get("/api/analytics/overview?range=invalid").status_code == 400
    assert client.get("/api/analytics/overview?start_date=2026-12-10&end_date=2026-12-01").status_code == 400
    assert client.get("/api/analytics/overview?start_date=2026-12-01").status_code == 400
    assert client.get("/api/analytics/overview?start_date=not-a-date&end_date=2026-12-01").status_code == 400
    assert client.get("/api/analytics/safety-zones?zone_type=unknown").status_code == 400
    assert client.get(f"/api/analytics/overview?department_id={ids['d1']}&camera_id={ids['c2']}").status_code == 400
    assert client.get("/api/analytics/export?format=doc").status_code == 400
