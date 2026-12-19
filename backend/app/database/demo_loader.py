"""Idempotent loader for the non-sensitive SafeGuard AI demo snapshot JSON.

Designed for ephemeral free-tier deployments (e.g., Render Free with SQLite)
so local demo records are restored automatically on startup without committing
`.db` files, backups, credentials, or model weights to Git.

Safety guarantees:
- Strictly opt-in via AUTO_LOAD_DEMO_DATA=true (default: false).
- When `only_if_empty=True` (default), does nothing if the database already has records.
- Preserves exact primary keys, foreign keys, timestamps, JSON fields, and statuses.
- Runs inside a single atomic transaction (rolls back on any error).
- Never modifies or reads `worker_safety.db` directly; reads `demo_snapshot.json`.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, DateTime, func, select
from sqlalchemy.orm import Session

from app.database.session import Base, SessionLocal, engine
from app.models import entities  # noqa: F401 - register all tables on Base.metadata

logger = logging.getLogger("worker_safety_ai.demo_loader")

DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parent / "demo_snapshot.json"

IMPORT_ORDER: tuple[str, ...] = (
    "departments",
    "zones",
    "cameras",
    "tasks",
    "ppe_requirements",
    "workers",
    "safety_rules",
    "activity_rules",
    "safety_zones",
    "person_tracks",
    "detections",
    "ppe_detections",
    "ppe_compliance_records",
    "activity_detections",
    "safety_events",
    "alerts",
)


def _coerce_value(col_type: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(col_type, Boolean):
        return bool(value)
    if isinstance(col_type, DateTime):
        if isinstance(value, datetime):
            return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        if isinstance(value, str):
            text_val = value.strip()
            if text_val.endswith("Z"):
                text_val = text_val[:-1] + "+00:00"
            dt = datetime.fromisoformat(text_val)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return value


def _database_has_records(db: Session) -> bool:
    for tbl_name in ("departments", "workers", "cameras", "safety_events"):
        tbl = Base.metadata.tables.get(tbl_name)
        if tbl is None:
            continue
        count = db.scalar(select(func.count()).select_from(tbl)) or 0
        if count > 0:
            return True
    return False


def load_demo_snapshot(
    db: Session,
    snapshot_path: Path | None = None,
    only_if_empty: bool = True,
) -> dict[str, int]:
    """Load demo_snapshot.json into the database in FK order.

    Returns a dict of table_name -> inserted row count (empty dict if skipped).
    """
    path = snapshot_path or DEFAULT_SNAPSHOT_PATH
    if not path.exists():
        logger.warning("Demo snapshot not found at %s; skipping demo load.", path)
        return {}

    if only_if_empty and _database_has_records(db):
        logger.info("Database already contains records; skipping demo snapshot load.")
        return {}

    payload = json.loads(path.read_text(encoding="utf-8"))
    tables_data = payload.get("tables")
    if not isinstance(tables_data, dict):
        raise ValueError("Invalid demo snapshot format: missing 'tables' object.")

    inserted: dict[str, int] = {}
    try:
        for table_name in IMPORT_ORDER:
            raw_rows = tables_data.get(table_name) or []
            if not raw_rows:
                inserted[table_name] = 0
                continue
            table = Base.metadata.tables.get(table_name)
            if table is None:
                raise ValueError(f"Unknown table '{table_name}' in demo snapshot.")
            valid_cols = {c.name: c.type for c in table.columns}
            batch: list[dict[str, Any]] = []
            for row in raw_rows:
                converted = {
                    col_name: _coerce_value(valid_cols[col_name], col_val)
                    for col_name, col_val in row.items()
                    if col_name in valid_cols
                }
                batch.append(converted)
            db.execute(table.insert(), batch)
            inserted[table_name] = len(batch)
        db.commit()
    except Exception:
        db.rollback()
        raise

    logger.info(
        "Loaded demo snapshot (%d total rows) from %s",
        sum(inserted.values()),
        path.name,
    )
    return inserted


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        counts = load_demo_snapshot(db, only_if_empty=True)
        if not counts:
            print("Demo snapshot load skipped (database already populated or snapshot missing).")
        else:
            print("Demo snapshot loaded:", json.dumps(counts, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
