"""Automatic Incident Creation & Alert Management service (Step 4.5).

Pipeline:
  AI Detection -> Event Validation -> Idempotent Incident Creation -> Alert Generation

Reuses existing `safety_events` and `alerts` tables cleanly.
Never creates incidents from suspected, pending, or unavailable detections.
Never invents worker identities (worker_id stays NULL when unknown).
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Alert, Camera, SafetyEvent

VALID_SEVERITIES = {"warning", "critical", "emergency"}
VALID_STATUSES = {"open", "acknowledged", "investigating", "resolved", "dismissed"}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _derive_title(violation_type: str, description: str) -> str:
    pretty = violation_type.replace("_", " ").strip().title()
    return pretty if pretty else description[:80]


def _derive_category(violation_type: str) -> str:
    vt = violation_type.lower()
    if "zone" in vt:
        return "safety_zone"
    if "phone" in vt or "running" in vt or "fall" in vt:
        return "unsafe_activity"
    if "helmet" in vt or "vest" in vt or "ppe" in vt:
        return "ppe_violation"
    return "general"


class IncidentService:
    """Thread-safe idempotent incident creator & status workflow manager."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def build_dedup_key(
        self,
        camera_id: int | None,
        violation_type: str,
        track_id: int | None = None,
        safety_zone_id: int | None = None,
        source_event_key: str | None = None,
    ) -> str:
        if source_event_key:
            return f"src:{source_event_key}"
        return (
            f"cam:{camera_id or 0}"
            f"|sz:{safety_zone_id or 0}"
            f"|trk:{track_id if track_id is not None else 'none'}"
            f"|type:{violation_type}"
        )

    def create_validated_incident(
        self,
        db: Session,
        *,
        camera: Camera,
        violation_type: str,
        severity: str,
        description: str,
        source_type: str,
        title: str | None = None,
        category: str | None = None,
        track_id: int | None = None,
        safety_zone_id: int | None = None,
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
        source_event_key: str | None = None,
        timestamp: datetime | None = None,
        cooldown_seconds: float | None = None,
    ) -> tuple[SafetyEvent | None, bool]:
        """Validate & idempotently create an incident + linked in-app alert.

        Returns (event_or_existing, created_bool).
        """
        sev = severity.strip().lower()
        if sev not in VALID_SEVERITIES:
            return None, False

        ts = _ensure_utc(timestamp or datetime.now(timezone.utc))
        cooldown = (
            get_settings().incident_cooldown_seconds
            if cooldown_seconds is None
            else float(cooldown_seconds)
        )
        dedup_key = self.build_dedup_key(
            camera_id=camera.id,
            violation_type=violation_type,
            track_id=track_id,
            safety_zone_id=safety_zone_id,
            source_event_key=source_event_key,
        )

        inc_title = (title or _derive_title(violation_type, description)).strip()
        inc_cat = category or _derive_category(violation_type)

        with self._lock:
            bind = db.get_bind()
            if bind is not None and bind.dialect.name == "sqlite" and not db.in_transaction():
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")

            # Exact source event key idempotency
            if source_event_key:
                exact = db.scalar(
                    select(SafetyEvent).where(SafetyEvent.dedup_key == dedup_key).limit(1)
                )
                if exact is not None:
                    return exact, False

            # Cooldown-based duplicate prevention
            if cooldown > 0:
                cutoff = ts - timedelta(seconds=cooldown)
                recent = db.scalar(
                    select(SafetyEvent)
                    .where(
                        SafetyEvent.dedup_key == dedup_key,
                        SafetyEvent.created_at >= cutoff,
                    )
                    .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
                    .limit(1)
                )
                if recent is not None:
                    return recent, False

            ev = SafetyEvent(
                worker_id=None,  # Unknown identity remains NULL
                camera_id=camera.id,
                department_id=camera.department_id,
                zone_id=camera.zone_id,
                safety_zone_id=safety_zone_id,
                track_id=track_id,
                title=inc_title,
                category=inc_cat,
                confidence=round(float(confidence), 4) if confidence is not None else None,
                dedup_key=dedup_key,
                violation_type=violation_type,
                severity=sev,
                description=description.strip(),
                status="open",
                source_type=source_type,
                event_metadata=metadata or {},
                status_history=[
                    {"status": "open", "at": ts.isoformat(), "note": f"Created by {source_type}"}
                ],
                created_at=ts,
            )
            try:
                db.add(ev)
                db.flush()

                alert = Alert(
                    event_id=ev.id,
                    title=inc_title,
                    message=ev.description,
                    alert_type=sev,
                    is_read=False,
                    acknowledged=False,
                    created_at=ts,
                )
                db.add(alert)
                db.commit()
                db.refresh(ev)
                return ev, True
            except IntegrityError:
                db.rollback()
                if source_event_key:
                    existing = db.scalar(
                        select(SafetyEvent).where(SafetyEvent.dedup_key == dedup_key).limit(1)
                    )
                    if existing is not None:
                        return existing, False
                raise
            except Exception:
                db.rollback()
                raise

    def create_from_activity(
        self,
        db: Session,
        camera: Camera,
        activity_item: dict[str, Any],
        cooldown_seconds: float | None = None,
    ) -> tuple[SafetyEvent | None, bool]:
        """Convert ONLY confirmed ('detected') unsafe activities into incidents."""
        if activity_item.get("verification_status") != "detected":
            return None, False
        act_type = str(activity_item.get("activity_type", ""))
        if act_type not in {"mobile_phone_usage", "running"}:
            return None, False
        tid = activity_item.get("track_id")
        conf = activity_item.get("confidence")
        sev = str(activity_item.get("severity", "warning"))
        desc = (
            f"Confirmed {act_type.replace('_', ' ')} detected on {camera.camera_code}"
            f"{f' (Track ID #{tid})' if tid is not None else ''}."
        )
        src_key = f"act:{activity_item['id']}" if activity_item.get("id") is not None else None
        return self.create_validated_incident(
            db,
            camera=camera,
            violation_type=act_type,
            severity=sev,
            description=desc,
            source_type="unsafe_activity_monitor",
            title=f"Confirmed {act_type.replace('_', ' ').title()}",
            category="unsafe_activity",
            track_id=tid,
            confidence=conf,
            metadata=activity_item.get("evidence_metadata"),
            source_event_key=src_key,
            cooldown_seconds=cooldown_seconds,
        )

    def create_from_ppe_compliance(
        self,
        db: Session,
        camera: Camera,
        ppe_model_status: str,
        compliance_item: dict[str, Any],
        cooldown_seconds: float | None = None,
    ) -> tuple[SafetyEvent | None, bool]:
        """Generate PPE violation incident ONLY when custom PPE model is genuinely loaded
        and missing PPE is confirmed (never for 'not_visible', 'uncertain', or unconfirmed frames).
        """
        if ppe_model_status != "loaded":
            return None, False
        if compliance_item.get("overall_status") != "non_compliant":
            return None, False

        missing: list[str] = []
        items_map = compliance_item.get("items")
        if isinstance(items_map, dict) and items_map:
            # Prefer confirmed multi-frame violations when 4-PPE breakdown is present
            confirmed = compliance_item.get("confirmed_violations")
            if isinstance(confirmed, list):
                for item_name in confirmed:
                    entry = items_map.get(item_name) or {}
                    if entry.get("status") == "violation" and entry.get("visible", True) and entry.get("required", True):
                        missing.append(str(item_name))
            else:
                for item_name, entry in items_map.items():
                    if (
                        isinstance(entry, dict)
                        and entry.get("status") == "violation"
                        and entry.get("confirmed") is True
                        and entry.get("visible", True)
                        and entry.get("required", True)
                    ):
                        missing.append(str(item_name))
        else:
            # Legacy 2-class payload fallback (e.g., direct caller without items dict)
            if compliance_item.get("helmet_status") == "not_detected":
                missing.append("helmet")
            if compliance_item.get("safety_vest_status") == "not_detected":
                missing.append("safety_vest")

        if not missing:
            return None, False

        tid = compliance_item.get("track_id")
        vtype = f"missing_{missing[0]}" if len(missing) == 1 else "ppe_violation"
        pretty_missing = ", ".join(m.replace("_", " ").title() for m in missing)
        desc = (
            f"Confirmed PPE violation ({pretty_missing}) on {camera.camera_code}"
            f"{f' (Track ID #{tid})' if tid is not None else ''}."
        )
        return self.create_validated_incident(
            db,
            camera=camera,
            violation_type=vtype,
            severity="critical",
            description=desc,
            source_type="ppe_compliance_monitor",
            title=f"PPE Violation: Missing {pretty_missing}",
            category="ppe_violation",
            track_id=tid,
            metadata=compliance_item,
            cooldown_seconds=cooldown_seconds,
        )

    def transition_status(
        self,
        db: Session,
        ev: SafetyEvent,
        next_status: str,
        note: str = "",
    ) -> SafetyEvent:
        if next_status not in VALID_STATUSES:
            raise ValueError(f"Unsupported incident status: {next_status}")
        now = datetime.now(timezone.utc)
        ev.status = next_status
        if next_status == "acknowledged" and ev.acknowledged_at is None:
            ev.acknowledged_at = now
        elif next_status == "resolved":
            ev.resolved_at = now
        elif next_status == "dismissed":
            ev.dismissal_reason = note.strip()
            ev.resolved_at = now
        elif next_status in {"open", "investigating"}:
            ev.resolved_at = None

        history = list(ev.status_history or [])
        history.append({"status": next_status, "at": now.isoformat(), "note": note.strip()})
        ev.status_history = history
        try:
            db.commit()
            db.refresh(ev)
        except Exception:
            db.rollback()
            raise
        return ev


incident_service = IncidentService()
