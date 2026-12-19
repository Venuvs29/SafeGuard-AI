import io
from PIL import Image
from fastapi.testclient import TestClient

from app.services.camera_service import sanitize_camera_source


def test_rtsp_credential_masking() -> None:
    raw = "rtsp://admin:SuperSecret123@192.168.1.40:554/stream1"
    masked = sanitize_camera_source(raw)
    assert "SuperSecret123" not in masked
    assert "admin" not in masked
    assert masked == "rtsp://***:***@192.168.1.40:554/stream1"


def test_camera_source_sanitized_in_api_response(client: TestClient, monkeypatch) -> None:
    from app.core.config import get_settings

    # Explicitly authorize this test's factory LAN IP (private IPs are denied by default)
    monkeypatch.setattr(get_settings(), "camera_allowed_rtsp_hosts", "10.0.0.25")

    depts = client.get("/api/departments").json()["items"]
    prod = next(d for d in depts if d["department_name"] == "Production")
    zone = client.get(f"/api/zones?department_id={prod['id']}").json()["items"][0]

    res = client.post(
        "/api/cameras",
        json={
            "camera_code": "CAM-RTSP-1",
            "camera_name": "RTSP Credential Test",
            "department_id": prod["id"],
            "zone_id": zone["id"],
            "camera_type": "rtsp",
            "camera_source": "rtsp://operator:TopSecret99@10.0.0.25:554/h264",
            "status": "offline",
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert "TopSecret99" not in body["camera_source"]
    assert "***:***" in body["camera_source"]
    cam_id = body["id"]

    status_res = client.get(f"/api/cameras/{cam_id}/status")
    assert status_res.status_code == 200
    assert "TopSecret99" not in status_res.json()["source_masked"]

    assert client.delete(f"/api/cameras/{cam_id}").status_code == 204


def test_camera_start_rejects_placeholder_source(client: TestClient) -> None:
    cam = client.get("/api/cameras").json()["items"][0]
    res = client.post(f"/api/cameras/{cam['id']}/start")
    assert res.status_code == 400
    assert "unconnected" in res.json()["detail"].lower()

    stop_res = client.post(f"/api/cameras/{cam['id']}/stop")
    assert stop_res.status_code == 200
    assert stop_res.json()["active"] is False


def test_vision_model_info_and_real_inference(client: TestClient) -> None:
    info_res = client.get("/api/vision/model-info?load=true")
    assert info_res.status_code == 200
    info = info_res.json()
    assert info["loaded"] is True, f"Model failed to load: {info.get('error')}"
    assert "person" in info["supported_target_classes"]
    # Pretrained COCO yolov8n must honestly report missing custom industrial classes
    assert "helmet" in info["unsupported_target_classes"]
    assert "safety_vest" in info["unsupported_target_classes"]
    assert "fire" in info["unsupported_target_classes"]
    assert "smoke" in info["unsupported_target_classes"]

    # Send a real RGB test image to POST /api/vision/infer
    cam = client.get("/api/cameras").json()["items"][0]
    img = Image.new("RGB", (320, 240), color=(220, 235, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)

    infer_res = client.post(
        "/api/vision/infer",
        data={"camera_id": str(cam["id"]), "conf": "0.25"},
        files={"frame": ("test.jpg", buf.getvalue(), "image/jpeg")},
    )
    assert infer_res.status_code == 200
    payload = infer_res.json()
    assert payload["camera_id"] == cam["id"]
    assert payload["frame_width"] == 320
    assert payload["frame_height"] == 240
    assert payload["processing_time_ms"] >= 0
    assert isinstance(payload["detections"], list)
    assert "helmet" in payload["unsupported_classes"]

    det_res = client.get(f"/api/vision/detections?camera_id={cam['id']}")
    assert det_res.status_code == 200
    assert isinstance(det_res.json(), list)
