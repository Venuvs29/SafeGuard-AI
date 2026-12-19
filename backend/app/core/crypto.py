"""Optional authenticated encryption at rest for camera sources (Batch 2).

Uses `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256) when BOTH:
  1. The `cryptography` package is installed, AND
  2. `CAMERA_CREDENTIAL_KEY` is configured in the backend environment.

Never uses homegrown/unauthenticated ciphers. Legacy plaintext rows remain
readable so existing databases never lose camera credentials silently.
"""
from __future__ import annotations

import logging

from app.core.config import get_settings

logger = logging.getLogger("worker_safety_ai.crypto")

ENCRYPTED_PREFIX = "enc:fernet:v1:"
_WARNED_NO_KEY = False


def _load_fernet_cls():
    try:
        from cryptography.fernet import Fernet, InvalidToken  # type: ignore[import-not-found]

        return Fernet, InvalidToken
    except ImportError:
        return None, Exception


def is_cryptography_installed() -> bool:
    fernet_cls, _ = _load_fernet_cls()
    return fernet_cls is not None


def is_encrypted_value(value: str) -> bool:
    return bool(value) and value.startswith(ENCRYPTED_PREFIX)


def is_camera_encryption_ready() -> bool:
    key = (get_settings().camera_credential_key or "").strip()
    return bool(key) and is_cryptography_installed()


def _get_fernet():
    key = (get_settings().camera_credential_key or "").strip()
    if not key:
        raise RuntimeError("CAMERA_CREDENTIAL_KEY is not configured.")
    fernet_cls, invalid_cls = _load_fernet_cls()
    if fernet_cls is None:
        raise RuntimeError(
            "CAMERA_CREDENTIAL_KEY is set, but the 'cryptography' package is not installed. "
            "Install it with `pip install cryptography`."
        )
    try:
        return fernet_cls(key.encode("utf-8")), invalid_cls
    except Exception as exc:
        raise RuntimeError("CAMERA_CREDENTIAL_KEY is not a valid Fernet key.") from exc


def has_url_credentials(source: str) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit((source or "").strip())
        return bool(parts.username is not None or parts.password is not None)
    except Exception:
        return False


def protect_camera_source(source: str) -> str:
    """Encrypt a camera source containing credentials when Fernet encryption is configured."""
    global _WARNED_NO_KEY
    raw = (source or "").strip()
    if not raw or is_encrypted_value(raw) or not has_url_credentials(raw):
        return raw

    settings = get_settings()
    key = (settings.camera_credential_key or "").strip()
    if key:
        fernet, _ = _get_fernet()
        token = fernet.encrypt(raw.encode("utf-8")).decode("ascii")
        return f"{ENCRYPTED_PREFIX}{token}"

    if settings.require_camera_encryption:
        raise RuntimeError(
            "REQUIRE_CAMERA_ENCRYPTION is enabled, but CAMERA_CREDENTIAL_KEY is not configured."
        )

    if settings.is_production and not _WARNED_NO_KEY:
        _WARNED_NO_KEY = True
        logger.warning(
            "Camera source contains credentials but CAMERA_CREDENTIAL_KEY is unset; "
            "credentials are stored unencrypted. Install 'cryptography' and set CAMERA_CREDENTIAL_KEY."
        )
    return raw


def unprotect_camera_source(stored: str) -> str:
    """Decrypt Fernet-protected camera sources; leave legacy plaintext readable."""
    value = (stored or "").strip()
    if not value or not is_encrypted_value(value):
        return value
    fernet, invalid_cls = _get_fernet()
    token = value[len(ENCRYPTED_PREFIX) :]
    try:
        return fernet.decrypt(token.encode("ascii")).decode("utf-8")
    except invalid_cls as exc:
        raise RuntimeError("Failed to decrypt stored camera credentials (wrong or rotated key).") from exc
