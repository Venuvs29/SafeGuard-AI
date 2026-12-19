"""Automated tests for Step 4.1: Real-Time Person Tracking with ByteTrack."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.session import Base
from app.models.entities import Camera, Department, Detection, PersonTrack, Worker, Zone
from app.services.tracking_service import CameraTrackingManager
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
    return db, cam1, cam2


def test_single_person_tracking_id_persists_across_frames() -> None:
    db, cam1, _ = _make_memory_db()
    mgr = CameraTrackingManager()

    # Frame 1
    out1 = mgr.update(
        cam1.id,
        [RawDetection("person", 0.91, 100, 100, 200, 300)],
        now=datetime.now(timezone.utc),
        db=db,
    )
    db.commit()
    assert out1.active_person_count == 1
    assert out1.unique_person_count == 1
    tid1 = out1.detection_track_ids[0]

    # Frame 2 (person moved slightly)
    out2 = mgr.update(
        cam1.id,
        [RawDetection("person", 0.89, 108, 102, 208, 302)],
        now=datetime.now(timezone.utc),
        db=db,
    )
    db.commit()
    assert out2.active_person_count == 1
    assert out2.unique_person_count == 1
    assert out2.detection_track_ids[0] == tid1

    # Frame 3 (person moved slightly again) — DB write should be throttled (NOT duplicated)
    out3 = mgr.update(
        cam1.id,
        [RawDetection("person", 0.92, 114, 104, 214, 304)],
        now=datetime.now(timezone.utc),
        db=db,
    )
    db.commit()
    assert out3.detection_track_ids[0] == tid1
    assert len(out3.should_persist_detection_indices) == 0  # throttled

    # Exactly 1 aggregated PersonTrack row in DB
    rows = db.scalars(select(PersonTrack).where(PersonTrack.camera_id == cam1.id)).all()
    assert len(rows) == 1
    assert rows[0].track_id == tid1
    db.close()


def test_multiple_persons_receive_distinct_ids_and_persist() -> None:
    db, cam1, _ = _make_memory_db()
    mgr = CameraTrackingManager()

    frame1 = [
        RawDetection("person", 0.93, 40, 80, 140, 280),
        RawDetection("person", 0.90, 360, 90, 470, 295),
        RawDetection("chair", 0.72, 210, 200, 280, 310),  # non-person untouched
    ]
    out1 = mgr.update(cam1.id, frame1, db=db)
    db.commit()

    assert out1.active_person_count == 2
    assert out1.unique_person_count == 2
    id_left = out1.detection_track_ids[0]
    id_right = out1.detection_track_ids[1]
    assert id_left != id_right
    assert 2 not in out1.detection_track_ids  # chair is NOT assigned a person track ID

    # Frame 2 with slight movement
    frame2 = [
        RawDetection("person", 0.92, 46, 82, 146, 282),
        RawDetection("person", 0.91, 354, 92, 464, 297),
    ]
    out2 = mgr.update(cam1.id, frame2, db=db)
    db.commit()
    assert out2.active_person_count == 2
    assert out2.unique_person_count == 2
    assert out2.detection_track_ids[0] == id_left
    assert out2.detection_track_ids[1] == id_right
    db.close()


def test_camera_isolation_and_reset() -> None:
    db, cam1, cam2 = _make_memory_db()
    mgr = CameraTrackingManager()

    out_c1 = mgr.update(cam1.id, [RawDetection("person", 0.9, 50, 50, 150, 250)], db=db)
    out_c2 = mgr.update(cam2.id, [RawDetection("person", 0.9, 50, 50, 150, 250)], db=db)
    db.commit()
    assert out_c1.session_id != out_c2.session_id
    assert out_c1.unique_person_count == 1
    assert out_c2.unique_person_count == 1

    # Reset camera 1 only; camera 2 stays active
    mgr.reset_camera(cam1.id, db=db)
    assert mgr.get_summary(cam1.id)["active_track_count"] == 0
    assert mgr.get_summary(cam1.id)["unique_person_count"] == 0
    assert mgr.get_summary(cam2.id)["active_track_count"] == 1

    ended_rows = db.scalars(
        select(PersonTrack).where(PersonTrack.camera_id == cam1.id, PersonTrack.status == "ended")
    ).all()
    assert len(ended_rows) == 1
    db.close()


def test_tracking_api_integration_and_no_duplicate_workers(client: TestClient) -> None:
    cam = client.get("/api/cameras").json()["items"][0]
    workers_before = client.get("/api/workers").json()["total"]

    # Reset any residual tracker state
    rst = client.post(f"/api/cameras/{cam['id']}/tracking/reset")
    assert rst.status_code == 200
    assert rst.json()["reset"] is True

    img = Image.new("RGB", (640, 480), color=(230, 242, 245))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    jpg = buf.getvalue()

    fake_frame_1 = [
        RawDetection("person", 0.94, 80, 90, 190, 340),
        RawDetection("person", 0.88, 380, 100, 490, 350),
    ]
    fake_frame_2 = [
        RawDetection("person", 0.93, 86, 92, 196, 342),
        RawDetection("person", 0.89, 376, 101, 486, 351),
    ]

    with patch("app.services.vision_service.vision_service.infer_image_bytes") as mock_infer:
        mock_infer.return_value = (fake_frame_1, 640, 480, 18.5)
        r1 = client.post(
            "/api/vision/infer",
            data={"camera_id": str(cam["id"]), "track": "true"},
            files={"frame": ("f1.jpg", jpg, "image/jpeg")},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["tracking_enabled"] is True
        assert b1["tracker_name"] == "bytetrack"
        assert b1["active_person_count"] == 2
        assert b1["unique_person_count"] == 2
        assert b1["persisted_detection_count"] == 2
        ids_1 = {d["track_id"] for d in b1["detections"]}
        assert len(ids_1) == 2 and None not in ids_1

        mock_infer.return_value = (fake_frame_2, 640, 480, 16.2)
        r2 = client.post(
            "/api/vision/infer",
            data={"camera_id": str(cam["id"]), "track": "true"},
            files={"frame": ("f2.jpg", jpg, "image/jpeg")},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        ids_2 = {d["track_id"] for d in b2["detections"]}
        assert ids_2 == ids_1  # IDs persisted!
        assert b2["persisted_detection_count"] == 0  # throttled (no DB flood)

    # Confirm workers table was NEVER touched / duplicated
    workers_after = client.get("/api/workers").json()["total"]
    assert workers_after == workers_before

    # Check GET /api/cameras/{id}/tracks
    trk_res = client.get(f"/api/cameras/{cam['id']}/tracks")
    assert trk_res.status_code == 200
    trk_body = trk_res.json()
    assert trk_body["active_track_count"] == 2
    assert trk_body["unique_person_count"] == 2
    assert len(trk_body["stored_tracks"]) == 2

    # Reset cleanly
    rst2 = client.post(f"/api/cameras/{cam['id']}/tracking/reset")
    assert rst2.status_code == 200
    assert client.get(f"/api/cameras/{cam['id']}/tracks").json()["active_track_count"] == 0
