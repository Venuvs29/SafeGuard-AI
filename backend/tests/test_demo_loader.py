"""Regression tests for demo_snapshot.json and idempotent demo_loader."""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.demo_loader import DEFAULT_SNAPSHOT_PATH, IMPORT_ORDER, load_demo_snapshot
from app.database.session import Base
from app.models.entities import Department, SafetyEvent, Worker

EXPECTED_COUNTS = {
    "departments": 4,
    "zones": 8,
    "cameras": 11,
    "tasks": 7,
    "ppe_requirements": 32,
    "workers": 8,
    "safety_rules": 5,
    "activity_rules": 3,
    "safety_zones": 0,
    "person_tracks": 14,
    "detections": 945,
    "ppe_detections": 0,
    "ppe_compliance_records": 0,
    "activity_detections": 2,
    "safety_events": 8,
    "alerts": 8,
}


def test_demo_snapshot_contains_no_secrets_or_credentials() -> None:
    raw = DEFAULT_SNAPSHOT_PATH.read_text(encoding="utf-8")
    assert not re.search(r"://[^:/@\s\"']+:[^@\s\"']+@", raw), "Credential-bearing URL found in snapshot"
    assert "scrypt$" not in raw, "Password hash found in snapshot"
    assert '"enc:' not in raw, "Encrypted secret blob found in snapshot"
    payload = json.loads(raw)
    assert payload["total_rows"] == sum(EXPECTED_COUNTS.values()) == 1055
    assert payload["counts"] == EXPECTED_COUNTS


def test_demo_loader_imports_exact_rows_and_is_idempotent(tmp_path: Path) -> None:
    db_file = tmp_path / "demo_load.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with Session() as db:
        counts = load_demo_snapshot(db, only_if_empty=True)
        assert counts == EXPECTED_COUNTS

        # Re-run must be a strict no-op
        second = load_demo_snapshot(db, only_if_empty=True)
        assert second == {}

        # Verify SQLite integrity & FK constraints on loaded data
        integrity = db.execute(text("PRAGMA integrity_check")).fetchall()
        fk_errors = db.execute(text("PRAGMA foreign_key_check")).fetchall()
        assert integrity == [("ok",)]
        assert fk_errors == []

        for tbl_name in IMPORT_ORDER:
            tbl = Base.metadata.tables[tbl_name]
            cnt = db.scalar(select(func.count()).select_from(tbl)) or 0
            assert cnt == EXPECTED_COUNTS[tbl_name], f"Row count mismatch for {tbl_name}"

        # Verify PK sequence continues cleanly past imported max ID
        max_dept_id = db.scalar(select(func.max(Department.id))) or 0
        new_dept = Department(
            department_code="DEPT-99",
            department_name="Quality Test",
            description="Post-import sequence check",
            status="active",
        )
        db.add(new_dept)
        db.commit()
        db.refresh(new_dept)
        assert new_dept.id == max_dept_id + 1

        assert db.scalar(select(func.count(Worker.id))) == 8
        assert db.scalar(select(func.count(SafetyEvent.id))) == 8

    engine.dispose()


def test_production_startup_autoloads_demo_snapshot_when_enabled(tmp_path: Path, monkeypatch) -> None:
    import main as main_mod

    db_file = tmp_path / "render_sim.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SimSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    pw = "Demo-Pass-Check-123!"
    users_json = json.dumps(
        [{"username": "demo_admin", "password_hash": hash_password(pw), "role": "admin"}]
    )

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", "https://safe-guard-ai-omega.vercel.app")
    monkeypatch.setenv("ALLOWED_HOSTS", "safeguard-ai-backend-0gjl.onrender.com,testserver")
    monkeypatch.setenv("TRUST_PROXY_PROTO", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "x" * 48)
    monkeypatch.setenv("AUTH_USERS_JSON", users_json)
    monkeypatch.setenv("AUTO_LOAD_DEMO_DATA", "true")
    monkeypatch.setenv("PPE_MODEL_PATH", " ")  # whitespace prevents .env fallback on Windows
    get_settings.cache_clear()

    monkeypatch.setattr(main_mod, "engine", engine)
    monkeypatch.setattr(main_mod, "SessionLocal", SimSession)

    from app.database.session import get_db

    def _override_db():
        db = SimSession()
        try:
            yield db
        finally:
            db.close()

    app = main_mod.create_app()
    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as tc:
            # Unauthenticated access must still return 401
            assert tc.get("/api/workers").status_code == 401

            login = tc.post("/api/auth/login", json={"username": "demo_admin", "password": pw})
            assert login.status_code == 200
            tok = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {tok}"}

            stats = tc.get("/api/dashboard/stats", headers=headers).json()
            assert stats["total_workers"] == 8
            assert stats["total_departments"] == 4
            assert stats["total_zones"] == 8
            assert stats["total_cameras"] == 11
            assert stats["active_incidents"] == 7  # 6 open + 1 acknowledged
            assert stats["resolved_incidents"] == 1

            assert len(tc.get("/api/departments", headers=headers).json()["items"]) == 4
            assert len(tc.get("/api/zones", headers=headers).json()["items"]) == 8
            assert len(tc.get("/api/cameras", headers=headers).json()["items"]) == 11
            assert len(tc.get("/api/workers", headers=headers).json()["items"]) == 8
            assert len(tc.get("/api/events", headers=headers).json()["items"]) == 8
            assert len(tc.get("/api/incidents", headers=headers).json()["items"]) == 8
            assert len(tc.get("/api/alerts", headers=headers).json()) == 8
            assert len(tc.get("/api/ppe-requirements", headers=headers).json()) == 32
            assert len(tc.get("/api/safety-rules", headers=headers).json()) == 5
            act_rules = tc.get("/api/activities/rules", headers=headers).json()
            assert len(act_rules["items"] if isinstance(act_rules, dict) else act_rules) == 3
            act_hist = tc.get("/api/activities/history", headers=headers).json()
            assert len(act_hist) == 2

            overview = tc.get("/api/analytics/overview", headers=headers)
            assert overview.status_code == 200

            ppe_sum = tc.get("/api/ppe/summary", headers=headers).json()
            assert ppe_sum["model_status"] == "pending"
            assert ppe_sum["total_records"] == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        get_settings.cache_clear()
