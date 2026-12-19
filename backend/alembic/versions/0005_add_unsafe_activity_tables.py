"""Add activity_rules and activity_detections tables (Step 4.4)

Revision ID: 0005_add_unsafe_activity_tables
Revises: 0004_add_polygon_safety_zones
Create Date: 2026-12-19 00:12:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_add_unsafe_activity_tables"
down_revision: Union[str, None] = "0004_add_polygon_safety_zones"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "activity_rules" not in existing:
        op.create_table(
            "activity_rules",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("activity_type", sa.String(length=64), nullable=False),
            sa.Column("display_name", sa.String(length=120), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("severity", sa.String(length=32), nullable=False),
            sa.Column("cooldown_seconds", sa.Float(), nullable=False),
            sa.Column("configuration", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("activity_type"),
        )
        op.create_index("ix_activity_rules_id", "activity_rules", ["id"])
        op.create_index("ix_activity_rules_activity_type", "activity_rules", ["activity_type"])
        op.create_index("ix_activity_rules_severity", "activity_rules", ["severity"])

    if "activity_detections" not in existing:
        op.create_table(
            "activity_detections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
            sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("worker_id", sa.Integer(), sa.ForeignKey("workers.id", ondelete="SET NULL"), nullable=True),
            sa.Column("track_id", sa.Integer(), nullable=True),
            sa.Column("session_id", sa.String(length=64), nullable=True),
            sa.Column("activity_type", sa.String(length=64), nullable=False),
            sa.Column("severity", sa.String(length=32), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("verification_status", sa.String(length=32), nullable=False),
            sa.Column("evidence_metadata", sa.JSON(), nullable=False),
            sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_activity_detections_id", "activity_detections", ["id"])
        op.create_index("ix_activity_detections_camera_id", "activity_detections", ["camera_id"])
        op.create_index("ix_activity_detections_department_id", "activity_detections", ["department_id"])
        op.create_index("ix_activity_detections_zone_id", "activity_detections", ["zone_id"])
        op.create_index("ix_activity_detections_worker_id", "activity_detections", ["worker_id"])
        op.create_index("ix_activity_detections_track_id", "activity_detections", ["track_id"])
        op.create_index("ix_activity_detections_session_id", "activity_detections", ["session_id"])
        op.create_index("ix_activity_detections_activity_type", "activity_detections", ["activity_type"])
        op.create_index("ix_activity_detections_severity", "activity_detections", ["severity"])
        op.create_index("ix_activity_detections_verification_status", "activity_detections", ["verification_status"])
        op.create_index("ix_activity_det_cam_type_time", "activity_detections", ["camera_id", "activity_type", "detected_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    if "activity_detections" in existing:
        op.drop_table("activity_detections")
    if "activity_rules" in existing:
        op.drop_table("activity_rules")
