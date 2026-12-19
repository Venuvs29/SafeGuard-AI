from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    department_name: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    zones: Mapped[list[Zone]] = relationship("Zone", back_populates="department", cascade="all, delete-orphan")
    cameras: Mapped[list[Camera]] = relationship("Camera", back_populates="department")
    workers: Mapped[list[Worker]] = relationship("Worker", back_populates="department")
    tasks: Mapped[list[Task]] = relationship("Task", back_populates="department")
    events: Mapped[list[SafetyEvent]] = relationship("SafetyEvent", back_populates="department")


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (Index("ix_zones_department_name", "department_id", "zone_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    zone_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    zone_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    zone_type: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    zone_configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    department: Mapped[Department] = relationship("Department", back_populates="zones")
    cameras: Mapped[list[Camera]] = relationship("Camera", back_populates="zone")
    workers: Mapped[list[Worker]] = relationship("Worker", back_populates="zone")
    ppe_requirements: Mapped[list[PpeRequirement]] = relationship("PpeRequirement", back_populates="zone")
    events: Mapped[list[SafetyEvent]] = relationship("SafetyEvent", back_populates="zone")


class Camera(Base):
    __tablename__ = "cameras"
    __table_args__ = (Index("ix_cameras_dept_zone_status", "department_id", "zone_id", "status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    camera_name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    camera_type: Mapped[str] = mapped_column(String(48), default="placeholder", nullable=False)
    camera_source: Mapped[str] = mapped_column(String(255), default="unconnected://placeholder", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="offline", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    department: Mapped[Department] = relationship("Department", back_populates="cameras")
    zone: Mapped[Zone] = relationship("Zone", back_populates="cameras")
    detections: Mapped[list[Detection]] = relationship("Detection", back_populates="camera")
    events: Mapped[list[SafetyEvent]] = relationship("SafetyEvent", back_populates="camera")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("department_id", "task_name", name="uq_tasks_dept_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False, index=True)

    department: Mapped[Department] = relationship("Department", back_populates="tasks")
    workers: Mapped[list[Worker]] = relationship("Worker", back_populates="task")
    ppe_requirements: Mapped[list[PpeRequirement]] = relationship("PpeRequirement", back_populates="task")


class Worker(Base):
    __tablename__ = "workers"
    __table_args__ = (Index("ix_workers_dept_zone", "department_id", "zone_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    worker_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    qr_token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), default="pending", nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    department: Mapped[Department] = relationship("Department", back_populates="workers")
    zone: Mapped[Zone] = relationship("Zone", back_populates="workers")
    task: Mapped[Task | None] = relationship("Task", back_populates="workers")
    detections: Mapped[list[Detection]] = relationship("Detection", back_populates="worker")
    events: Mapped[list[SafetyEvent]] = relationship("SafetyEvent", back_populates="worker")


class PpeRequirement(Base):
    __tablename__ = "ppe_requirements"
    __table_args__ = (
        Index("ix_ppe_task_zone", "task_id", "zone_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True, index=True
    )
    zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("zones.id", ondelete="CASCADE"), nullable=True, index=True
    )
    ppe_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    task: Mapped[Task | None] = relationship("Task", back_populates="ppe_requirements")
    zone: Mapped[Zone | None] = relationship("Zone", back_populates="ppe_requirements")


class SafetyRule(Base):
    __tablename__ = "safety_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    violation_type: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="warning", nullable=False, index=True)
    deduction_points: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Detection(Base):
    __tablename__ = "detections"
    __table_args__ = (Index("ix_detections_camera_time", "camera_id", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    class_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bounding_box: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    camera: Mapped[Camera] = relationship("Camera", back_populates="detections")
    worker: Mapped[Worker | None] = relationship("Worker", back_populates="detections")


class PersonTrack(Base):
    """Aggregated temporary person track per camera session (NOT a registered worker)."""

    __tablename__ = "person_tracks"
    __table_args__ = (
        UniqueConstraint("camera_id", "session_id", "track_id", name="uq_person_tracks_cam_session_track"),
        Index("ix_person_tracks_cam_status", "camera_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    track_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    class_name: Mapped[str] = mapped_column(String(32), default="person", nullable=False)
    last_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    last_bounding_box: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    frame_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PpeDetection(Base):
    """Raw PPE detection produced by the custom PPE YOLO model (Step 4.2)."""

    __tablename__ = "ppe_detections"
    __table_args__ = (Index("ix_ppe_detections_cam_time", "camera_id", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ppe_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bounding_box: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    association_status: Mapped[str] = mapped_column(String(24), default="unassociated", nullable=False)
    association_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PpeComplianceRecord(Base):
    """Evaluated per-track PPE compliance snapshot (throttled to avoid DB flooding)."""

    __tablename__ = "ppe_compliance_records"
    __table_args__ = (Index("ix_ppe_compliance_cam_status", "camera_id", "overall_status"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    helmet_status: Mapped[str] = mapped_column(String(24), default="unavailable", nullable=False)
    safety_vest_status: Mapped[str] = mapped_column(String(24), default="unavailable", nullable=False)
    overall_status: Mapped[str] = mapped_column(String(24), default="unavailable", nullable=False, index=True)
    confidence_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SafetyZonePolygon(Base):
    """Camera-scoped polygon safety zone with normalized [0..1] boundary points (Step 4.3)."""

    __tablename__ = "safety_zones"
    __table_args__ = (Index("ix_safety_zones_cam_active", "camera_id", "active"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    zone_type: Mapped[str] = mapped_column(String(32), default="restricted", nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="critical", nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    location_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True
    )
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    polygon_points: Mapped[list[dict[str, float]]] = mapped_column(JSON, default=list, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class SafetyEvent(Base):
    __tablename__ = "safety_events"
    __table_args__ = (
        Index("ix_events_dept_sev_status", "department_id", "severity", "status"),
        Index(
            "uq_safety_events_source_dedup_key",
            "dedup_key",
            unique=True,
            sqlite_where=text("dedup_key IS NOT NULL AND dedup_key LIKE 'src:%'"),
            postgresql_where=text("dedup_key IS NOT NULL AND dedup_key LIKE 'src:%'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    camera_id: Mapped[int | None] = mapped_column(
        ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True, index=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    safety_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "safety_zones.id",
            name="fk_safety_events_safety_zone_id_safety_zones",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    dedup_key: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    violation_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="warning", nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(48), default="seed_demo", nullable=False)
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    dismissal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_history: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    worker: Mapped[Worker | None] = relationship("Worker", back_populates="events")
    camera: Mapped[Camera | None] = relationship("Camera", back_populates="events")
    department: Mapped[Department] = relationship("Department", back_populates="events")
    zone: Mapped[Zone] = relationship("Zone", back_populates="events")
    alerts: Mapped[list[Alert]] = relationship("Alert", back_populates="event", cascade="all, delete-orphan")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_ack_time", "acknowledged", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("safety_events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), default="warning", nullable=False, index=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    event: Mapped[SafetyEvent] = relationship("SafetyEvent", back_populates="alerts")


class ActivityRule(Base):
    """Configurable threshold & cooldown rules for unsafe activity detection (Step 4.4)."""

    __tablename__ = "activity_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    activity_type: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="warning", nullable=False, index=True)
    cooldown_seconds: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ActivityDetection(Base):
    """Persisted real unsafe activity evidence (separate from Step 4.5 automatic incidents)."""

    __tablename__ = "activity_detections"
    __table_args__ = (Index("ix_activity_det_cam_type_time", "camera_id", "activity_type", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(
        ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    worker_id: Mapped[int | None] = mapped_column(
        ForeignKey("workers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    activity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="warning", nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="suspected", nullable=False, index=True)
    evidence_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
