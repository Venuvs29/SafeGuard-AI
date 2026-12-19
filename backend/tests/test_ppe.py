"""Automated tests for Step 4.2: Custom PPE Detection & Spatial Association."""
from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import get_settings
from app.services.ppe_service import (
    PpeDetectionService,
    RawPpeDetection,
    associate_ppe_with_persons,
)
from app.services.vision_service import RawDetection


def _sample_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (640, 480), color=(220, 235, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_ppe_pending_when_model_path_unset(client: TestClient) -> None:
    get_settings.cache_clear()
    info = client.get("/api/ppe/model-info?load=true")
    assert info.status_code == 200
    body = info.json()
    assert body["status"] == "pending"
    assert body["loaded"] is False
    assert body["supported_ppe_classes"] == []
    assert set(body["unsupported_ppe_classes"]) == {"helmet", "safety_vest"}

    health = client.get("/api/ppe/health")
    assert health.status_code == 200
    assert health.json()["status"] == "pending"

    cam = client.get("/api/cameras").json()["items"][0]
    infer = client.post(
        "/api/ppe/infer",
        data={"camera_id": str(cam["id"])},
        files={"frame": ("f.jpg", _sample_jpeg_bytes(), "image/jpeg")},
    )
    assert infer.status_code == 503  # Never returns fake PPE detections!


def test_ppe_unavailable_when_missing_file_or_wrong_classes(tmp_path: Path) -> None:
    svc = PpeDetectionService()
    with patch("app.services.ppe_service.get_settings") as mock_settings:
        s = get_settings().model_copy(
            update={"ppe_model_path": str(tmp_path / "does_not_exist.pt")}
        )
        mock_settings.return_value = s
        info = svc.get_model_info(load_if_needed=True)
        assert info["status"] == "unavailable"
        assert info["loaded"] is False
        assert "not found" in (info["error"] or "").lower()

    # Point at yolov8n.pt (COCO) — lacks helmet & safety_vest -> must report unavailable
    coco_path = Path(__file__).resolve().parents[1] / "yolov8n.pt"
    if coco_path.exists():
        svc2 = PpeDetectionService()
        with patch("app.services.ppe_service.get_settings") as mock_settings:
            s2 = get_settings().model_copy(update={"ppe_model_path": str(coco_path)})
            mock_settings.return_value = s2
            info2 = svc2.get_model_info(load_if_needed=True)
            assert info2["status"] == "unavailable"
            assert info2["supported_ppe_classes"] == []
            assert set(info2["unsupported_ppe_classes"]) == {"helmet", "safety_vest"}


def test_ppe_spatial_association_states() -> None:
    # Two separated persons
    persons = [
        {"track_id": 1, "bounding_box": {"x1": 100, "y1": 100, "x2": 220, "y2": 400}},
        {"track_id": 2, "bounding_box": {"x1": 400, "y1": 100, "x2": 520, "y2": 400}},
    ]
    ppe = [
        # Reliable helmet inside person 1 head region
        RawPpeDetection("helmet", "hardhat", 0.91, 130, 100, 190, 155),
        # Reliable vest inside person 1 torso region
        RawPpeDetection("safety_vest", "safety_vest", 0.88, 120, 175, 200, 290),
    ]
    assoc, comp = associate_ppe_with_persons(ppe, persons, ["helmet", "safety_vest"])
    assert len(assoc) == 2
    assert all(a.association_status == "matched" and a.track_id == 1 for a in assoc)

    c1 = next(c for c in comp if c.track_id == 1)
    c2 = next(c for c in comp if c.track_id == 2)
    assert c1.helmet_status == "detected"
    assert c1.safety_vest_status == "detected"
    assert c1.overall_status == "compliant"

    assert c2.helmet_status == "not_detected"
    assert c2.safety_vest_status == "not_detected"
    assert c2.overall_status == "non_compliant"

    # Partial class support (helmet only) -> cannot mark fully compliant
    _, comp_partial = associate_ppe_with_persons(ppe[:1], persons[:1], ["helmet"])
    assert comp_partial[0].helmet_status == "detected"
    assert comp_partial[0].safety_vest_status == "unavailable"
    assert comp_partial[0].overall_status == "uncertain"

    # Ambiguous overlap between two close persons -> must mark uncertain
    close_persons = [
        {"track_id": 10, "bounding_box": {"x1": 100, "y1": 100, "x2": 220, "y2": 400}},
        {"track_id": 11, "bounding_box": {"x1": 160, "y1": 100, "x2": 280, "y2": 400}},
    ]
    shared_helmet = [RawPpeDetection("helmet", "helmet", 0.84, 165, 105, 215, 155)]
    assoc_amb, comp_amb = associate_ppe_with_persons(shared_helmet, close_persons, ["helmet", "safety_vest"])
    assert assoc_amb[0].association_status == "uncertain"
    assert all(c.overall_status == "uncertain" for c in comp_amb)


def test_combined_vision_pipeline_with_mocked_ppe_persistence(client: TestClient) -> None:
    cam = client.get("/api/cameras").json()["items"][0]
    client.post(f"/api/cameras/{cam['id']}/tracking/reset")

    fake_persons = [RawDetection("person", 0.94, 100, 100, 220, 400)]
    fake_ppe = [
        RawPpeDetection("helmet", "hardhat", 0.92, 130, 100, 190, 155),
        RawPpeDetection("safety_vest", "safety_vest", 0.87, 120, 180, 200, 290),
    ]
    fake_info = {
        "status": "loaded",
        "loaded": True,
        "model_path": "mock_custom_ppe.pt",
        "device": "cpu",
        "img_size": 416,
        "conf_threshold": 0.35,
        "target_ppe_classes": ["helmet", "safety_vest"],
        "model_classes": ["hardhat", "safety_vest"],
        "supported_ppe_classes": ["helmet", "safety_vest"],
        "unsupported_ppe_classes": [],
        "helmet_supported": True,
        "safety_vest_supported": True,
        "assoc_min_containment": 0.55,
        "assoc_uncertain_margin": 0.30,
        "error": None,
    }

    with (
        patch("app.services.vision_service.vision_service.infer_image_bytes", return_value=(fake_persons, 640, 480, 15.0)),
        patch("app.services.ppe_service.ppe_service.get_model_info", return_value=fake_info),
        patch("app.services.ppe_service.ppe_service.infer_image_bytes", return_value=(fake_ppe, 640, 480, 12.0)),
    ):
        res = client.post(
            "/api/vision/infer",
            data={"camera_id": str(cam["id"]), "track": "true"},
            files={"frame": ("combined.jpg", _sample_jpeg_bytes(), "image/jpeg")},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ppe_status"] == "loaded"
        assert body["active_person_count"] == 1
        assert len(body["ppe_detections"]) == 2
        assert len(body["person_ppe_compliance"]) == 1
        assert body["person_ppe_compliance"][0]["overall_status"] == "compliant"

    # Verify DB persistence endpoints
    det_rows = client.get(f"/api/ppe/detections?camera_id={cam['id']}").json()
    assert len(det_rows) == 2
    assert {r["ppe_type"] for r in det_rows} == {"helmet", "safety_vest"}

    comp_rows = client.get(f"/api/ppe/compliance-events?camera_id={cam['id']}").json()
    assert len(comp_rows) == 1
    assert comp_rows[0]["overall_status"] == "compliant"
    assert comp_rows[0]["worker_id"] is None
