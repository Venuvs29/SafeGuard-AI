"""Complete endpoint-by-endpoint RBAC authorization audit test.

Introspects every registered FastAPI HTTP route under /api/* and verifies:
- Public endpoints remain accessible without credentials.
- Every protected endpoint returns HTTP 401 when unauthenticated.
- Every endpoint returns HTTP 403 for roles not permitted by resolve_required_roles().
- Authorized roles never receive HTTP 401 or HTTP 403.
- Request-body role injection cannot escalate privileges.
"""
from __future__ import annotations

import json
import re

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, resolve_required_roles

_PUBLIC_PATHS = {
    ("GET", "/api/health"),
    ("GET", "/api/auth/status"),
    ("POST", "/api/auth/login"),
}


def _concrete_path(route_path: str) -> str:
    # Substitute path parameters with harmless dummy values (int IDs or activity_type)
    path = re.sub(r"\{activity_type\}", "running", route_path)
    return re.sub(r"\{[^}]+\}", "999999", path)


def _setup_role_tokens(monkeypatch) -> dict[str, str]:
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret_key", "f" * 48)
    monkeypatch.setattr(settings, "api_key", None)
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    users = [
        {"username": "final_admin", "password_hash": hash_password("Adm1n-Final-Pass!"), "role": "admin"},
        {"username": "final_op", "password_hash": hash_password("Op3r-Final-Pass!"), "role": "operator"},
        {"username": "final_viewer", "password_hash": hash_password("V1ew-Final-Pass!"), "role": "viewer"},
    ]
    monkeypatch.setattr(settings, "auth_users_json", json.dumps(users))
    return {
        role: create_access_token(uname, role, settings, ttl_seconds=120)[0]
        for uname, role in (
            ("final_admin", "admin"),
            ("final_op", "operator"),
            ("final_viewer", "viewer"),
        )
    }


def test_every_registered_http_route_enforces_auth_and_rbac(client: TestClient, monkeypatch) -> None:
    tokens = _setup_role_tokens(monkeypatch)
    headers_by_role = {role: {"Authorization": f"Bearer {tok}"} for role, tok in tokens.items()}

    api_routes = [
        r
        for r in client.app.routes
        if isinstance(r, APIRoute) and r.path.startswith("/api/")
    ]
    assert len(api_routes) >= 70

    checked = 0
    for route in api_routes:
        concrete = _concrete_path(route.path)
        for method in sorted(route.methods or ()):
            if method in {"HEAD", "OPTIONS"}:
                continue
            # Skip infinite MJPEG stream body check (tested separately for 401/403)
            if route.path == "/api/cameras/{camera_id}/stream":
                res_unauth = client.get(concrete)
                assert res_unauth.status_code == 401, f"Stream must reject unauth: {concrete}"
                checked += 1
                continue

            if (method, route.path) in _PUBLIC_PATHS:
                res_pub = client.request(method, concrete, json={} if method == "POST" else None)
                assert res_pub.status_code not in {401, 403}, f"Public route blocked: {method} {route.path}"
                checked += 1
                continue

            # 1. Unauthenticated MUST return 401
            unauth_res = client.request(method, concrete, json={} if method in {"POST", "PUT", "PATCH"} else None)
            assert unauth_res.status_code == 401, f"Expected 401 for unauth {method} {route.path}, got {unauth_res.status_code}"

            # 2. Every role checked against exact RBAC matrix
            allowed_roles = resolve_required_roles(method, concrete)
            for role in ("viewer", "operator", "admin"):
                res = client.request(
                    method,
                    concrete,
                    headers=headers_by_role[role],
                    json={} if method in {"POST", "PUT", "PATCH"} else None,
                )
                if role in allowed_roles:
                    assert res.status_code not in {401, 403}, (
                        f"Role '{role}' wrongly denied on {method} {route.path}: got {res.status_code}"
                    )
                else:
                    assert res.status_code == 403, (
                        f"Role '{role}' MUST get 403 on {method} {route.path}, got {res.status_code}"
                    )
            checked += 1

    assert checked >= 70


def test_request_body_role_injection_cannot_escalate_privileges(client: TestClient, monkeypatch) -> None:
    _setup_role_tokens(monkeypatch)
    login_res = client.post(
        "/api/auth/login",
        json={"username": "final_viewer", "password": "V1ew-Final-Pass!", "role": "admin"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["user"]["role"] == "viewer"
    tok = login_res.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()
    assert me["role"] == "viewer"
    # Still denied admin mutation even after attempting role injection at login
    denied = client.post(
        "/api/departments",
        json={"department_code": "ESC-1", "department_name": "Escalated", "role": "admin"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert denied.status_code == 403
