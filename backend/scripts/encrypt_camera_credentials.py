"""Safely encrypt legacy plaintext RTSP credentials in the cameras table (Batch 2.1).

Usage (always back up the database first!):
  python scripts/encrypt_camera_credentials.py --dry-run
  python scripts/encrypt_camera_credentials.py --apply

Requires:
  1. `pip install cryptography`
  2. `CAMERA_CREDENTIAL_KEY=<valid Fernet key>` in backend environment / .env
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select

from app.core.crypto import (
    has_url_credentials,
    is_camera_encryption_ready,
    is_encrypted_value,
    protect_camera_source,
)
from app.database.session import SessionLocal
from app.models.entities import Camera


def main() -> int:
    parser = argparse.ArgumentParser(description="Encrypt legacy plaintext camera credentials at rest.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="Report cameras to encrypt (default).")
    mode.add_argument("--apply", action="store_true", help="Encrypt matching rows in place (back up DB first!).")
    args = parser.parse_args()

    apply_changes = bool(args.apply)
    if apply_changes and not is_camera_encryption_ready():
        print(
            "ERROR: Cannot encrypt credentials. Install 'cryptography' and set CAMERA_CREDENTIAL_KEY first.",
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as db:
        cameras = db.scalars(select(Camera).order_by(Camera.id.asc())).all()
        candidates = [
            c for c in cameras if c.camera_source and has_url_credentials(c.camera_source) and not is_encrypted_value(c.camera_source)
        ]
        already_encrypted = sum(1 for c in cameras if c.camera_source and is_encrypted_value(c.camera_source))
        print(f"Total cameras: {len(cameras)} | Already encrypted: {already_encrypted} | Legacy plaintext with creds: {len(candidates)}")

        for cam in candidates:
            if apply_changes:
                cam.camera_source = protect_camera_source(cam.camera_source)
                print(f"  [ENCRYPTED] camera_id={cam.id} code={cam.camera_code}")
            else:
                print(f"  [WOULD ENCRYPT] camera_id={cam.id} code={cam.camera_code}")

        if apply_changes and candidates:
            db.commit()
            print("Committed encrypted camera credentials successfully.")
        elif not apply_changes:
            print("Dry-run only. No database changes made.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
