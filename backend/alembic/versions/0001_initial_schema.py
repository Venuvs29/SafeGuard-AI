"""Initial Worker Safety AI schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-18 22:05:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("department_code", sa.String(length=32), nullable=False),
        sa.Column("department_name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("department_code"),
        sa.UniqueConstraint("department_name"),
    )
    op.create_index("ix_departments_id", "departments", ["id"])
    op.create_index("ix_departments_department_code", "departments", ["department_code"])
    op.create_index("ix_departments_department_name", "departments", ["department_name"])
    op.create_index("ix_departments_status", "departments", ["status"])

    op.create_table(
        "zones",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("zone_code", sa.String(length=32), nullable=False),
        sa.Column("zone_name", sa.String(length=120), nullable=False),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("zone_type", sa.String(length=64), nullable=False),
        sa.Column("zone_configuration", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("zone_code"),
    )
    op.create_index("ix_zones_id", "zones", ["id"])
    op.create_index("ix_zones_zone_code", "zones", ["zone_code"])
    op.create_index("ix_zones_zone_name", "zones", ["zone_name"])
    op.create_index("ix_zones_department_id", "zones", ["department_id"])
    op.create_index("ix_zones_department_name", "zones", ["department_id", "zone_name"])

    op.create_table(
        "cameras",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camera_code", sa.String(length=32), nullable=False),
        sa.Column("camera_name", sa.String(length=150), nullable=False),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("camera_type", sa.String(length=48), nullable=False),
        sa.Column("camera_source", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("camera_code"),
    )
    op.create_index("ix_cameras_id", "cameras", ["id"])
    op.create_index("ix_cameras_camera_code", "cameras", ["camera_code"])
    op.create_index("ix_cameras_camera_name", "cameras", ["camera_name"])
    op.create_index("ix_cameras_department_id", "cameras", ["department_id"])
    op.create_index("ix_cameras_zone_id", "cameras", ["zone_id"])
    op.create_index("ix_cameras_status", "cameras", ["status"])
    op.create_index("ix_cameras_dept_zone_status", "cameras", ["department_id", "zone_id", "status"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.UniqueConstraint("department_id", "task_name", name="uq_tasks_dept_name"),
    )
    op.create_index("ix_tasks_id", "tasks", ["id"])
    op.create_index("ix_tasks_task_name", "tasks", ["task_name"])
    op.create_index("ix_tasks_department_id", "tasks", ["department_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])

    op.create_table(
        "workers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("worker_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("qr_token", sa.String(length=64), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("worker_code"),
        sa.UniqueConstraint("qr_token"),
    )
    op.create_index("ix_workers_id", "workers", ["id"])
    op.create_index("ix_workers_worker_code", "workers", ["worker_code"])
    op.create_index("ix_workers_name", "workers", ["name"])
    op.create_index("ix_workers_department_id", "workers", ["department_id"])
    op.create_index("ix_workers_zone_id", "workers", ["zone_id"])
    op.create_index("ix_workers_task_id", "workers", ["task_id"])
    op.create_index("ix_workers_qr_token", "workers", ["qr_token"])
    op.create_index("ix_workers_verification_status", "workers", ["verification_status"])
    op.create_index("ix_workers_dept_zone", "workers", ["department_id", "zone_id"])

    op.create_table(
        "ppe_requirements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="CASCADE"), nullable=True),
        sa.Column("ppe_type", sa.String(length=64), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_ppe_requirements_id", "ppe_requirements", ["id"])
    op.create_index("ix_ppe_requirements_task_id", "ppe_requirements", ["task_id"])
    op.create_index("ix_ppe_requirements_zone_id", "ppe_requirements", ["zone_id"])
    op.create_index("ix_ppe_requirements_ppe_type", "ppe_requirements", ["ppe_type"])
    op.create_index("ix_ppe_task_zone", "ppe_requirements", ["task_id", "zone_id"])

    op.create_table(
        "safety_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rule_name", sa.String(length=120), nullable=False),
        sa.Column("violation_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("deduction_points", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.UniqueConstraint("violation_type"),
    )
    op.create_index("ix_safety_rules_id", "safety_rules", ["id"])
    op.create_index("ix_safety_rules_violation_type", "safety_rules", ["violation_type"])
    op.create_index("ix_safety_rules_severity", "safety_rules", ["severity"])

    op.create_table(
        "detections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
        sa.Column("worker_id", sa.Integer(), sa.ForeignKey("workers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("class_name", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("bounding_box", sa.JSON(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_detections_id", "detections", ["id"])
    op.create_index("ix_detections_camera_id", "detections", ["camera_id"])
    op.create_index("ix_detections_worker_id", "detections", ["worker_id"])
    op.create_index("ix_detections_class_name", "detections", ["class_name"])
    op.create_index("ix_detections_camera_time", "detections", ["camera_id", "detected_at"])

    op.create_table(
        "safety_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("worker_id", sa.Integer(), sa.ForeignKey("workers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("violation_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_safety_events_id", "safety_events", ["id"])
    op.create_index("ix_safety_events_worker_id", "safety_events", ["worker_id"])
    op.create_index("ix_safety_events_camera_id", "safety_events", ["camera_id"])
    op.create_index("ix_safety_events_department_id", "safety_events", ["department_id"])
    op.create_index("ix_safety_events_zone_id", "safety_events", ["zone_id"])
    op.create_index("ix_safety_events_violation_type", "safety_events", ["violation_type"])
    op.create_index("ix_safety_events_severity", "safety_events", ["severity"])
    op.create_index("ix_safety_events_status", "safety_events", ["status"])
    op.create_index("ix_events_dept_sev_status", "safety_events", ["department_id", "severity", "status"])

    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("safety_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("alert_type", sa.String(length=32), nullable=False),
        sa.Column("acknowledged", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alerts_id", "alerts", ["id"])
    op.create_index("ix_alerts_event_id", "alerts", ["event_id"])
    op.create_index("ix_alerts_alert_type", "alerts", ["alert_type"])
    op.create_index("ix_alerts_acknowledged", "alerts", ["acknowledged"])
    op.create_index("ix_alerts_ack_time", "alerts", ["acknowledged", "created_at"])


def downgrade() -> None:
    op.drop_table("alerts")
    op.drop_table("safety_events")
    op.drop_table("detections")
    op.drop_table("safety_rules")
    op.drop_table("ppe_requirements")
    op.drop_table("workers")
    op.drop_table("tasks")
    op.drop_table("cameras")
    op.drop_table("zones")
    op.drop_table("departments")
