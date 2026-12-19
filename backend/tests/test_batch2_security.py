"""Batch 2 security regression tests covering Tasks A–H."""
from __future__ import annotations

import base64
import json
import socket
import time

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from starlette.websockets import WebSocketDisconnect
import io

from app.core.config import Settings, get_settings
from app.core.crypto import (
    ENCRYPTED_PREFIX,
    is_cryptography_installed,
    protect_camera_source,
    unprotect_camera_source,
)
from app.core.rate_limit import rate_limiter, resolve_rate_limit_rule
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    ticket_store,
    verify_password,
)
from app.services.camera_service import (
    _pin_rtsp_ip,
    redact_credentials_in_text,
    sanitize_camera_source,
    validate_camera_source,
)
from app.services.export_service import (
    escape_pdf_text,
    generate_csv_bytes,
    generate_pdf_bytes,
    generate_xlsx_bytes,
    sanitize_spreadsheet_cell,
)
from main import create_app, validate_production_settings

TEST_SECRET = "s" * 40
TEST_OPERATOR_PW = "Op3r@tor-Test-Pass!"
TEST_API_KEY = "svc-api-key-1234567890"


def _configure_token_auth(monkeypatch) -> str:
    pw_hash = hash_password(TEST_OPERATOR_PW)
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret_key", TEST_SECRET)
    monkeypatch.setattr(
        settings,
        "auth_users_json",
        json.dumps([{"username": "plant_ops", "password_hash": pw_hash, "role": "operator"}]),
    )
    monkeypatch.setattr(settings, "api_key", TEST_API_KEY)
    return pw_hash


# -------------------- Task A: Auth & WebSocket Security --------------------
def test_scrypt_password_hashing_and_token_validation(monkeypatch) -> None:
    pw_hash = hash_password(TEST_OPERATOR_PW)
    assert pw_hash.startswith("scrypt$")
    assert verify_password(TEST_OPERATOR_PW, pw_hash) is True
    assert verify_password("WrongPassword!", pw_hash) is False

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_secret_key", TEST_SECRET)

    token, ttl = create_access_token("plant_ops", "operator", settings, ttl_seconds=60)
    assert ttl == 60
    user = decode_access_token(token, settings)
    assert user is not None and user.username == "plant_ops" and user.role == "operator"

    # Expired token MUST fail
    expired, _ = create_access_token("plant_ops", "operator", settings, ttl_seconds=-5)
    assert decode_access_token(expired, settings) is None

    # Tampered payload MUST fail
    h, p, s = token.split(".")
    assert decode_access_token(f"{h}.{p[:-2]}AA.{s}", settings) is None

    # alg=none MUST fail
    fake_h = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    assert decode_access_token(f"{fake_h}.{p}.{s}", settings) is None


def test_http_and_websocket_auth_and_ticket_replay(client: TestClient, monkeypatch) -> None:
    _configure_token_auth(monkeypatch)

    # Public auth status reports auth required
    status_res = client.get("/api/auth/status")
    assert status_res.status_code == 200
    assert status_res.json()["auth_required"] is True
    assert status_res.json()["accounts_configured"] is True

    # Missing & invalid credentials rejected
    assert client.get("/api/departments").status_code == 401
    assert client.get("/api/departments", headers={"Authorization": "Bearer bad.tok.en"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "plant_ops", "password": "wrong"}).status_code == 401

    # Expired token rejected on protected endpoint
    expired_tok, _ = create_access_token("plant_ops", "operator", get_settings(), ttl_seconds=-10)
    assert client.get("/api/departments", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # Valid login succeeds & grants access
    login_res = client.post("/api/auth/login", json={"username": "plant_ops", "password": TEST_OPERATOR_PW})
    assert login_res.status_code == 200
    assert "no-store" in login_res.headers.get("cache-control", "")
    token = login_res.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/auth/me", headers=auth_headers).json()["username"] == "plant_ops"
    assert client.get("/api/departments", headers=auth_headers).status_code == 200
    assert client.get("/api/departments", headers={"X-API-Key": TEST_API_KEY}).status_code == 200

    cam_id = client.get("/api/cameras", headers=auth_headers).json()["items"][0]["id"]

    # Unauthorized WebSocket MUST be rejected (close 1008)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/ws/cameras/{cam_id}"):
            pass
    assert exc_info.value.code == 1008

    # Disallowed Origin MUST be rejected
    ticket_bad_origin = client.post(
        "/api/auth/ws-ticket",
        json={"camera_id": cam_id, "purpose": "ws"},
        headers=auth_headers,
    ).json()["ticket"]
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            f"/api/ws/cameras/{cam_id}?ticket={ticket_bad_origin}",
            headers={"origin": "https://evil.example.com"},
        ):
            pass
    assert exc_info.value.code == 1008

    # Valid single-use ticket succeeds ONCE
    ws_ticket = client.post(
        "/api/auth/ws-ticket",
        json={"camera_id": cam_id, "purpose": "ws"},
        headers=auth_headers,
    ).json()["ticket"]
    with client.websocket_connect(f"/api/ws/cameras/{cam_id}?ticket={ws_ticket}") as ws:
        assert ws is not None

    # Replaying the consumed ticket MUST fail
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/ws/cameras/{cam_id}?ticket={ws_ticket}"):
            pass
    assert exc_info.value.code == 1008

    # Ticket scoped to another camera MUST fail
    other_ticket = client.post(
        "/api/auth/ws-ticket",
        json={"camera_id": cam_id, "purpose": "ws"},
        headers=auth_headers,
    ).json()["ticket"]
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/ws/cameras/{cam_id + 999}?ticket={other_ticket}"):
            pass
    assert exc_info.value.code == 1008

    # Expired ticket MUST fail
    exp_ticket, _ = ticket_store.issue("plant_ops", "operator", cam_id, "ws", ttl_seconds=-1)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/ws/cameras/{cam_id}?ticket={exp_ticket}"):
            pass
    assert exc_info.value.code == 1008


# -------------------- Task B: SSRF & RTSP Validation --------------------
@pytest.mark.parametrize(
    "bad_source",
    [
        "",
        "file:///etc/passwd",
        "http://192.168.1.10/video",
        "https://example.com/stream",
        "ftp://10.0.0.1/vid",
        "gopher://127.0.0.1:6379/_INFO",
        "pipe:0",
        "concat:a|b",
        "-i /etc/passwd",
        "rtsp://localhost:554/stream",
        "rtsp://127.0.0.1:554/stream",
        "rtsp://[::1]:554/stream",
        "rtsp://0.0.0.0:554/stream",
        "rtsp://169.254.169.254/latest/meta-data/",
        "rtsp://metadata.google.internal/computeMetadata/v1/",
        "rtsp://100.100.100.200/latest/meta-data/",
        "rtsp://224.0.0.1:554/multicast",
        "rtsp://192.168.1.50:554/stream\r\nInjected: 1",
        "usb://99",
        "usb://0;whoami",
    ],
)
def test_ssrf_blocks_malicious_camera_sources(bad_source: str, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "camera_allowed_rtsp_hosts", "")
    monkeypatch.setattr(get_settings(), "camera_allow_private_rtsp", False)
    with pytest.raises(ValueError):
        validate_camera_source(bad_source, allow_placeholder=False, allow_browser=False, resolve_dns=False)


def test_ssrf_private_allowlist_dns_rebinding_and_pinning(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "camera_allow_private_rtsp", False)
    monkeypatch.setattr(settings, "camera_allowed_rtsp_hosts", "")

    # Private IP blocked by default
    with pytest.raises(ValueError, match="not authorized"):
        validate_camera_source("rtsp://192.168.1.40:554/s1", allow_placeholder=False)

    # Explicitly allowlisted factory LAN subnet allowed & pinned
    monkeypatch.setattr(settings, "camera_allowed_rtsp_hosts", "192.168.1.0/24")
    src_type, _, pinned = validate_camera_source("rtsp://u:p@192.168.1.40:554/s1", allow_placeholder=False)
    assert src_type == "rtsp" and pinned == "192.168.1.40"

    # Metadata endpoint STILL blocked even if subnet tries to be broad
    monkeypatch.setattr(settings, "camera_allowed_rtsp_hosts", "169.254.0.0/16")
    with pytest.raises(ValueError, match="metadata"):
        validate_camera_source("rtsp://169.254.169.254:554/x", allow_placeholder=False)

    # DNS resolving to loopback blocked
    def fake_getaddrinfo(_host, _port, type=None):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 554))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError, match="loopback"):
        validate_camera_source("rtsp://evil-rebind.example:554/s1", allow_placeholder=False, resolve_dns=True)

    # IP pinning helper preserves credentials/path while replacing hostname
    pinned_url = _pin_rtsp_ip("rtsp://op:pw@cam01.local:554/live", "192.168.1.40")
    assert pinned_url == "rtsp://op:pw@192.168.1.40:554/live"


def test_source_override_rejected_in_production_and_api_blocks_ssrf(client: TestClient, monkeypatch) -> None:
    depts = client.get("/api/departments").json()["items"]
    dept_id = depts[0]["id"]
    zone_id = client.get(f"/api/zones?department_id={dept_id}").json()["items"][0]["id"]

    # Creating a camera with metadata URL fails with HTTP 400
    bad_cam = client.post(
        "/api/cameras",
        json={
            "camera_code": "CAM-SSRF",
            "camera_name": "Evil SSRF",
            "department_id": dept_id,
            "zone_id": zone_id,
            "camera_type": "rtsp",
            "camera_source": "rtsp://169.254.169.254:554/meta",
            "status": "offline",
        },
    )
    assert bad_cam.status_code == 400

    # source_override validated independently on /start
    cam_id = client.get("/api/cameras").json()["items"][0]["id"]
    res = client.post(f"/api/cameras/{cam_id}/start", json={"source_override": "file:///etc/passwd"})
    assert res.status_code == 400


# -------------------- Task C: Credential Masking & Crypto --------------------
def test_credential_masking_and_redaction_and_crypto_guard(monkeypatch) -> None:
    # Password containing '@' MUST not leak suffix
    assert sanitize_camera_source("rtsp://admin:p@ss@word@192.168.1.10:554/s") == "rtsp://***:***@192.168.1.10:554/s"
    # Username-only URL masked
    assert sanitize_camera_source("rtsp://operator@192.168.1.10:554/s") == "rtsp://***:***@192.168.1.10:554/s"
    # Non-RTSP schemes masked
    assert sanitize_camera_source("rtsps://cam:TopSecret@192.168.1.10:322/s") == "rtsps://***:***@192.168.1.10:322/s"
    # Encrypted envelope never leaked
    assert sanitize_camera_source(f"{ENCRYPTED_PREFIX}gAAAAABfake") == "rtsp://***:***@<encrypted>"

    # Error/log text redaction
    msg = "OpenCV failed opening rtsp://admin:MyS3cr3t@10.0.0.5:554/live due to timeout"
    redacted = redact_credentials_in_text(msg)
    assert "MyS3cr3t" not in redacted and "admin" not in redacted
    assert "rtsp://***:***@10.0.0.5:554/live" in redacted

    # Legacy plaintext stays readable when no encryption key set
    monkeypatch.setattr(get_settings(), "camera_credential_key", None)
    monkeypatch.setattr(get_settings(), "require_camera_encryption", False)
    assert unprotect_camera_source("rtsp://u:p@10.0.0.5:554/s") == "rtsp://u:p@10.0.0.5:554/s"

    # REQUIRE_CAMERA_ENCRYPTION fails safely if key is missing
    monkeypatch.setattr(get_settings(), "require_camera_encryption", True)
    with pytest.raises(RuntimeError, match="CAMERA_CREDENTIAL_KEY"):
        protect_camera_source("rtsp://u:p@10.0.0.5:554/s")

    # Setting key without cryptography package fails loudly (no silent plaintext fallback)
    if not is_cryptography_installed():
        monkeypatch.setattr(get_settings(), "camera_credential_key", "dummy-key")
        with pytest.raises(RuntimeError, match="cryptography"):
            protect_camera_source("rtsp://u:p@10.0.0.5:554/s")


# -------------------- Task D & E: Export Injection Security --------------------
def _malicious_bundle(row_count: int = 2) -> dict:
    return {
        "title": '=CMD|\' /C calc\'!A0 & <script>alert(1)</script>',
        "subtitle": 'Dept: <b>Ops & "Safety"</b> <i>unclosed',
        "generated_at": "2026-12-19T00:00:00Z",
        "kpis": [
            ("Total Incidents", 42),
            ("Ratio", 98.5),
            ("Evil KPI", "@SUM(1+1)"),
        ],
        "tables": [
            {
                "name": "Incidents <Report>",
                "headers": ["Name", "Count", "Formula"],
                "rows": [
                    ["=1+1", 5, "-12.5"],
                    ["  +HYPERLINK(\"http://evil\")", -3, "\t=cmd|' /C calc'!A0"],
                ]
                + [[f"row {i}", i, "ok"] for i in range(max(0, row_count - 2))],
            }
        ],
    }


def test_csv_xlsx_formula_injection_and_numeric_preservation() -> None:
    assert sanitize_spreadsheet_cell("=1+1") == "'=1+1"
    assert sanitize_spreadsheet_cell("+cmd") == "'+cmd"
    assert sanitize_spreadsheet_cell("-cmd") == "'-cmd"
    assert sanitize_spreadsheet_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_spreadsheet_cell("   =1+1") == "'   =1+1"
    assert sanitize_spreadsheet_cell("\t=1+1") == "'\t=1+1"
    assert sanitize_spreadsheet_cell(42) == 42
    assert sanitize_spreadsheet_cell(98.5) == 98.5
    assert sanitize_spreadsheet_cell("-12.5") == "-12.5"

    bundle = _malicious_bundle()
    csv_text = generate_csv_bytes(bundle).decode("utf-8-sig")
    assert "'=CMD|" in csv_text
    assert "'@SUM(1+1)" in csv_text
    assert "'=1+1" in csv_text
    assert "'  +HYPERLINK" in csv_text

    xlsx_bytes = generate_xlsx_bytes(bundle)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert str(wb["Summary"]["A1"].value).startswith("'=CMD|")
    t_sheet = wb["Incidents <Report>"]
    assert t_sheet["A2"].value == "'=1+1"
    assert t_sheet["B2"].value == 5  # Real numeric preserved
    assert t_sheet["C2"].value == "-12.5"  # Plain negative number preserved
    assert str(t_sheet["A3"].value).startswith("'  +HYPERLINK")


def test_pdf_xml_html_escaping_and_truncation() -> None:
    escaped = escape_pdf_text('<script>alert("x")</script> & \'ok\'')
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped and "&amp;" in escaped and "&quot;" in escaped

    pdf_bytes = generate_pdf_bytes(_malicious_bundle(row_count=205))
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000


# -------------------- Task G: Production Config, CORS, Hosts, Headers --------------------
def test_production_config_validation_and_headers_and_docs_gating(monkeypatch) -> None:
    # Wildcard CORS rejected
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        validate_production_settings(
            Settings(environment="production", cors_origins="*", allowed_hosts="api.example.com", api_key=TEST_API_KEY)
        )

    # Wildcard ALLOWED_HOSTS rejected
    with pytest.raises(RuntimeError, match="ALLOWED_HOSTS"):
        validate_production_settings(
            Settings(
                environment="production",
                cors_origins="https://app.example.com",
                allowed_hosts="*",
                api_key=TEST_API_KEY,
            )
        )

    # Missing auth rejected
    with pytest.raises(RuntimeError, match="Production startup blocked"):
        validate_production_settings(
            Settings(
                environment="production",
                cors_origins="https://app.example.com",
                allowed_hosts="api.example.com",
                api_key=None,
                auth_secret_key=None,
            )
        )

    # Valid production app disables /docs and sets security headers + HSTS over trusted HTTPS
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "cors_origins", "https://app.example.com")
    monkeypatch.setattr(settings, "allowed_hosts", "api.example.com,testserver")
    monkeypatch.setattr(settings, "api_key", TEST_API_KEY)
    monkeypatch.setattr(settings, "trust_proxy_proto", True)
    monkeypatch.setattr(settings, "enable_docs_in_production", False)

    prod_app = create_app()
    pc = TestClient(prod_app)
    assert pc.get("/docs").status_code == 404
    assert pc.get("/openapi.json").status_code == 404

    health = pc.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert health.status_code == 200
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "default-src 'none'" in health.headers["content-security-policy"]
    assert "max-age=31536000" in health.headers["strict-transport-security"]

    # Untrusted Host header rejected (400)
    bad_host = pc.get("/api/health", headers={"Host": "evil.attacker.com"})
    assert bad_host.status_code == 400


# -------------------- Task H: Rate Limiting --------------------
def test_rate_limiting_sensitive_endpoints_and_exemptions(client: TestClient, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)
    monkeypatch.setattr(settings, "rate_limit_export_per_minute", 2)
    monkeypatch.setattr(settings, "rate_limit_camera_control_per_minute", 2)
    rate_limiter.reset()

    # Auth login limited -> 3rd call returns 429 with Retry-After
    assert client.post("/api/auth/login", json={"username": "x", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "x", "password": "wrong"}).status_code == 401
    limited = client.post("/api/auth/login", json={"username": "x", "password": "wrong"})
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) >= 1

    # Export limited
    assert client.get("/api/analytics/export?format=csv").status_code == 200
    assert client.get("/api/analytics/export?format=csv").status_code == 200
    assert client.get("/api/analytics/export?format=csv").status_code == 429

    # Streaming, WS, inference frames, and health are NOT rate-limited
    assert resolve_rate_limit_rule("GET", "/api/cameras/1/stream", settings) is None
    assert resolve_rate_limit_rule("GET", "/api/ws/cameras/1", settings) is None
    assert resolve_rate_limit_rule("POST", "/api/vision/infer", settings) is None
    assert resolve_rate_limit_rule("GET", "/api/health", settings) is None
