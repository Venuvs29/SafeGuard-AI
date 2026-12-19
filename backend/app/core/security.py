"""Authentication, token signing, password hashing, and WebSocket ticket helpers (Batch 2).

Uses Python standard library primitives only:
- Password hashing: hashlib.scrypt with random per-user salt & constant-time compare.
- Access tokens: HS256 JWT-compatible signed tokens (HMAC-SHA256) with exp/iat/sub/role/jti.
- WebSocket / MJPEG stream tickets: short-lived, single-use opaque CSPRNG tokens scoped
  to a single camera_id and purpose so long-lived credentials never appear in URLs or logs.

NO default accounts and NO hardcoded secrets exist anywhere in this module.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings, get_settings

logger = logging.getLogger("worker_safety_ai.security")

VALID_ROLES = frozenset({"admin", "operator", "viewer"})
ALL_ROLES = frozenset({"admin", "operator", "viewer"})
OPERATOR_OR_ADMIN = frozenset({"admin", "operator"})
ADMIN_ONLY = frozenset({"admin"})


def resolve_required_roles(method: str, path: str) -> frozenset[str]:
    """Central RBAC permission matrix enforced on every /api/* endpoint.

    Returns the set of roles permitted to perform `(method, path)`:
    - admin: full access (configuration, rules, cameras, departments, zones, workers, ops)
    - operator: read-only + camera start/stop/reset, inference, incident/alert workflows
    - viewer: strictly read-only dashboards, monitoring, reports, incidents, and WS/stream tickets
    """
    m = method.upper()
    p = path.rstrip("/") or "/"

    # Authenticated self-service routes
    if p in {"/api/auth/me", "/api/auth/logout", "/api/auth/ws-ticket"}:
        return ALL_ROLES

    # All GET/HEAD read-only endpoints (analytics, exports, dashboards, lists, streams)
    if m in {"GET", "HEAD"}:
        return ALL_ROLES

    # Operational actions permitted to operator & admin (forbidden to viewer)
    if m == "POST" and p.startswith("/api/cameras/") and (
        p.endswith("/start") or p.endswith("/stop") or p.endswith("/tracking/reset")
    ):
        return OPERATOR_OR_ADMIN

    if m == "POST" and p in {"/api/vision/infer", "/api/ppe/infer"}:
        return OPERATOR_OR_ADMIN

    if m == "POST" and p.startswith("/api/incidents/") and (
        p.endswith("/acknowledge")
        or p.endswith("/investigate")
        or p.endswith("/resolve")
        or p.endswith("/dismiss")
    ):
        return OPERATOR_OR_ADMIN

    if m in {"POST", "PUT"} and (p == "/api/alerts/read-all" or p.startswith("/api/alerts/")):
        return OPERATOR_OR_ADMIN

    if m in {"POST", "PUT"} and (p == "/api/events" or p.startswith("/api/events/")):
        return OPERATOR_OR_ADMIN

    # All remaining mutations (departments, zones, cameras config, workers, tasks,
    # safety-rules, activity rules, safety-zones polygons) require admin role.
    return ADMIN_ONLY


def is_role_authorized(role: str, method: str, path: str) -> bool:
    return role.strip().lower() in resolve_required_roles(method, path)
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str) -> str:
    """Create a salted scrypt password hash formatted as `scrypt$n$r$p$salt_b64$dk_b64`."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64url_encode(salt)}${_b64url_encode(dk)}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a salted scrypt hash using constant-time comparison."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = _b64url_decode(parts[4])
        expected = _b64url_decode(parts[5])
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


# Precomputed dummy hash used when username is unknown to keep response timing uniform
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


@dataclass(frozen=True)
class AuthenticatedUser:
    username: str
    role: str
    auth_method: str  # "token" | "api_key" | "ticket" | "local_dev"
    token_id: str | None = None
    expires_at: int | None = None


def load_configured_users(settings: Settings | None = None) -> dict[str, dict[str, str]]:
    """Load explicitly provisioned operator accounts from AUTH_USERS_JSON.

    Expected format:
      [{"username": "ops", "password_hash": "scrypt$...", "role": "operator"}]
    Monitored workers in the SQLite `workers` table are NEVER treated as login accounts.
    """
    cfg = settings or get_settings()
    raw = (cfg.auth_users_json or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AUTH_USERS_JSON is not valid JSON.") from exc
    if not isinstance(data, list):
        raise RuntimeError("AUTH_USERS_JSON must be a JSON array of account objects.")
    users: dict[str, dict[str, str]] = {}
    for item in data:
        if not isinstance(item, dict):
            raise RuntimeError("Each entry in AUTH_USERS_JSON must be a JSON object.")
        username = str(item.get("username", "")).strip()
        pw_hash = str(item.get("password_hash", "")).strip()
        role = str(item.get("role", "operator")).strip().lower()
        if not username or not pw_hash.startswith("scrypt$"):
            raise RuntimeError("Each AUTH_USERS_JSON entry requires 'username' and a scrypt 'password_hash'.")
        if role not in VALID_ROLES:
            raise RuntimeError(f"Invalid role '{role}' in AUTH_USERS_JSON; allowed: {sorted(VALID_ROLES)}.")
        users[username] = {"username": username, "password_hash": pw_hash, "role": role}
    return users


def authenticate_credentials(username: str, password: str, settings: Settings | None = None) -> AuthenticatedUser | None:
    cfg = settings or get_settings()
    users = load_configured_users(cfg)
    entry = users.get(username.strip())
    if entry is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, entry["password_hash"]):
        return None
    return AuthenticatedUser(username=entry["username"], role=entry["role"], auth_method="token")


def create_access_token(
    username: str,
    role: str,
    settings: Settings | None = None,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    """Sign an HS256 JWT-compatible access token using AUTH_SECRET_KEY."""
    cfg = settings or get_settings()
    secret = (cfg.auth_secret_key or "").strip()
    if len(secret) < 32:
        raise RuntimeError("AUTH_SECRET_KEY must be configured with at least 32 characters.")
    now = int(time.time())
    ttl = int(ttl_seconds if ttl_seconds is not None else cfg.auth_access_token_minutes * 60)
    exp = now + ttl
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "role": role,
        "typ": "access",
        "iat": now,
        "exp": exp,
        "jti": secrets.token_hex(12),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}", ttl


def decode_access_token(token: str, settings: Settings | None = None) -> AuthenticatedUser | None:
    """Validate HS256 signature, algorithm, token type, and expiration."""
    cfg = settings or get_settings()
    secret = (cfg.auth_secret_key or "").strip()
    if not token or len(secret) < 32:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    header_b64, payload_b64, sig_b64 = parts
    try:
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None

        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256" or header.get("typ") != "JWT":
            return None

        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if payload.get("typ") != "access":
            return None
        now = int(time.time())
        exp = int(payload["exp"])
        iat = int(payload["iat"])
        if exp <= now or iat > now + 30:
            return None
        sub = str(payload.get("sub", "")).strip()
        role = str(payload.get("role", "")).strip().lower()
        if not sub or role not in VALID_ROLES:
            return None
        return AuthenticatedUser(
            username=sub,
            role=role,
            auth_method="token",
            token_id=str(payload.get("jti", "")) or None,
            expires_at=exp,
        )
    except Exception:
        return None


def is_auth_required(settings: Settings | None = None) -> bool:
    """Auth is required when explicitly enabled, in production, or when any credential is configured."""
    cfg = settings or get_settings()
    return bool(
        cfg.is_production
        or cfg.auth_enabled
        or (cfg.api_key and cfg.api_key.strip())
        or (cfg.auth_secret_key and cfg.auth_secret_key.strip() and cfg.auth_users_json and cfg.auth_users_json.strip())
    )


def verify_api_key(provided: str, settings: Settings | None = None) -> AuthenticatedUser | None:
    cfg = settings or get_settings()
    expected = (cfg.api_key or "").strip()
    if not expected or not provided:
        return None
    if hmac.compare_digest(provided, expected):
        return AuthenticatedUser(username="api-key-client", role="admin", auth_method="api_key")
    return None


def authenticate_request_headers(
    authorization: str | None,
    x_api_key: str | None,
    settings: Settings | None = None,
) -> AuthenticatedUser | None:
    cfg = settings or get_settings()
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            user = decode_access_token(value.strip(), cfg)
            if user is not None:
                return user
    if x_api_key:
        user = verify_api_key(x_api_key.strip(), cfg)
        if user is not None:
            return user
    return None


@dataclass(frozen=True)
class _TicketEntry:
    username: str
    role: str
    camera_id: int
    purpose: str  # "ws" | "stream"
    expires_at: float


class OneTimeTicketStore:
    """Process-local, single-use, short-lived ticket store for WS & MJPEG streams."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tickets: dict[str, _TicketEntry] = {}

    def issue(
        self,
        username: str,
        role: str,
        camera_id: int,
        purpose: str,
        ttl_seconds: int = 30,
    ) -> tuple[str, int]:
        if purpose not in {"ws", "stream"}:
            raise ValueError("Invalid ticket purpose.")
        now = time.monotonic()
        ticket = secrets.token_urlsafe(32)
        with self._lock:
            self._prune_locked(now)
            self._tickets[ticket] = _TicketEntry(
                username=username,
                role=role,
                camera_id=int(camera_id),
                purpose=purpose,
                expires_at=now + ttl_seconds,
            )
        return ticket, ttl_seconds

    def consume(self, ticket: str, camera_id: int, purpose: str) -> AuthenticatedUser | None:
        if not ticket:
            return None
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            entry = self._tickets.pop(ticket, None)
        if entry is None:
            return None
        if entry.expires_at <= now:
            return None
        if entry.camera_id != int(camera_id) or entry.purpose != purpose:
            return None
        return AuthenticatedUser(username=entry.username, role=entry.role, auth_method="ticket")

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, v in self._tickets.items() if v.expires_at <= now]
        for k in expired:
            del self._tickets[k]


ticket_store = OneTimeTicketStore()


def is_ws_origin_allowed(origin: str | None, settings: Settings | None = None) -> bool:
    """Check WebSocket Origin header against configured CORS_ORIGINS."""
    if not origin:
        # Non-browser clients (CLI/TestClient) typically omit Origin
        return True
    cfg = settings or get_settings()
    allowed = cfg.cors_origin_list
    if "*" in allowed and not cfg.is_production:
        return True
    return origin.strip() in allowed


def auth_status_summary(settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    has_api_key = bool(cfg.api_key and cfg.api_key.strip())
    has_secret = bool(cfg.auth_secret_key and len(cfg.auth_secret_key.strip()) >= 32)
    try:
        has_users = bool(load_configured_users(cfg))
    except RuntimeError:
        has_users = False
    has_token_auth = has_secret and has_users
    required = is_auth_required(cfg)
    if not required:
        mode = "disabled"
    elif has_token_auth and has_api_key:
        mode = "token_or_api_key"
    elif has_token_auth:
        mode = "token"
    elif has_api_key:
        mode = "api_key"
    else:
        mode = "unconfigured"
    return {
        "auth_required": required,
        "auth_mode": mode,
        "accounts_configured": has_users,
        "token_auth_enabled": has_token_auth,
        "api_key_enabled": has_api_key,
    }


def _cli() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "hash-password":
        import getpass

        pw = getpass.getpass("Enter operator password (min 8 chars): ")
        confirm = getpass.getpass("Confirm password: ")
        if pw != confirm:
            print("Passwords do not match.", file=sys.stderr)
            raise SystemExit(1)
        print(hash_password(pw))
    else:
        print("Usage: python -m app.core.security hash-password")


if __name__ == "__main__":
    _cli()
