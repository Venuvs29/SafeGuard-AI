"""Add ppe_detections and ppe_compliance_records tables (Step 4.2)

Revision ID: 0003_add_ppe_tracking
Revises: 0002_add_tracking_tables
Create Date: 2026-12-18 23:44:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_add_ppe_tracking"
down_revision: Union[str, None] = "0002_add_tracking_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "ppe_detections" not in existing:
        op.create_table(
            "ppe_detections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
            sa.Column("track_id", sa.Integer(), nullable=True),
            sa.Column("worker_id", sa.Integer(), sa.ForeignKey("workers.id", ondelete="SET NULL"), nullable=True),
            sa.Column("ppe_type", sa.String(length=32), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("bounding_box", sa.JSON(), nullable=False),
            sa.Column("association_status", sa.String(length=24), nullable=False),
            sa.Column("association_score", sa.Float(), nullable=False),
            sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_ppe_detections_id", "ppe_detections", ["id"])
        op.create_index("ix_ppe_detections_camera_id", "ppe_detections", ["camera_id"])
        op.create_index("ix_ppe_detections_track_id", "ppe_detections", ["track_id"])
        op.create_index("ix_ppe_detections_worker_id", "ppe_detections", ["worker_id"])
        op.create_index("ix_ppe_detections_ppe_type", "ppe_detections", ["ppe_type"])
        op.create_index("ix_ppe_detections_cam_time", "ppe_detections", ["camera_id", "detected_at"])

    if "ppe_compliance_records" not in existing:
        op.create_table(
            "ppe_compliance_records",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
            sa.Column("session_id", sa.String(length=64), nullable=True),
            sa.Column("track_id", sa.Integer(), nullable=True),
            sa.Column("worker_id", sa.Integer(), sa.ForeignKey("workers.id", ondelete="SET NULL"), nullable=True),
            sa.Column("helmet_status", sa.String(length=24), nullable=False),
            sa.Column("safety_vest_status", sa.String(length=24), nullable=False),
            sa.Column("overall_status", sa.String(length=24), nullable=False),
            sa.Column("confidence_summary", sa.JSON(), nullable=False),
            sa.Column("model_name", sa.String(length=255), nullable=True),
            sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_ppe_compliance_records_id", "ppe_compliance_records", ["id"])
        op.create_index("ix_ppe_compliance_records_camera_id", "ppe_compliance_records", ["camera_id"])
        op.create_index("ix_ppe_compliance_records_session_id", "ppe_compliance_records", ["session_id"])
        op.create_index("ix_ppe_compliance_records_track_id", "ppe_compliance_records", ["track_id"])
        op.create_index("ix_ppe_compliance_records_worker_id", "ppe_compliance_records", ["worker_id"])
        op.create_index("ix_ppe_compliance_records_overall_status", "ppe_compliance_records", ["overall_status"])
        op.create_index("ix_ppe_compliance_cam_status", "ppe_compliance_records", ["camera_id", "overall_status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    if "ppe_compliance_records" in existing:
        op.drop_table("ppe_compliance_records")
    if "ppe_detections" in existing:
        op.drop_table("ppe_detections")
