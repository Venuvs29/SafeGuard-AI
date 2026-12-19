"""Add safety_zones polygon table and safety_zone_id/track_id/event_metadata on safety_events (Step 4.3)

Revision ID: 0004_add_polygon_safety_zones
Revises: 0003_add_ppe_tracking
Create Date: 2026-12-18 23:49:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_add_polygon_safety_zones"
down_revision: Union[str, None] = "0003_add_ppe_tracking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "safety_zones" not in existing_tables:
        op.create_table(
            "safety_zones",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("zone_type", sa.String(length=32), nullable=False),
            sa.Column("severity", sa.String(length=32), nullable=False),
            sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("location_zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True),
            sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
            sa.Column("polygon_points", sa.JSON(), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_safety_zones_id", "safety_zones", ["id"])
        op.create_index("ix_safety_zones_name", "safety_zones", ["name"])
        op.create_index("ix_safety_zones_zone_type", "safety_zones", ["zone_type"])
        op.create_index("ix_safety_zones_severity", "safety_zones", ["severity"])
        op.create_index("ix_safety_zones_department_id", "safety_zones", ["department_id"])
        op.create_index("ix_safety_zones_location_zone_id", "safety_zones", ["location_zone_id"])
        op.create_index("ix_safety_zones_camera_id", "safety_zones", ["camera_id"])
        op.create_index("ix_safety_zones_active", "safety_zones", ["active"])
        op.create_index("ix_safety_zones_cam_active", "safety_zones", ["camera_id", "active"])

    event_cols = {col["name"] for col in inspector.get_columns("safety_events")}
    with op.batch_alter_table("safety_events") as batch_op:
        if "safety_zone_id" not in event_cols:
            batch_op.add_column(sa.Column("safety_zone_id", sa.Integer(), nullable=True))
            batch_op.create_index("ix_safety_events_safety_zone_id", ["safety_zone_id"])
        if "track_id" not in event_cols:
            batch_op.add_column(sa.Column("track_id", sa.Integer(), nullable=True))
            batch_op.create_index("ix_safety_events_track_id", ["track_id"])
        if "event_metadata" not in event_cols:
            batch_op.add_column(sa.Column("event_metadata", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    event_cols = {col["name"] for col in inspector.get_columns("safety_events")}
    with op.batch_alter_table("safety_events") as batch_op:
        if "event_metadata" in event_cols:
            batch_op.drop_column("event_metadata")
        if "track_id" in event_cols:
            batch_op.drop_index("ix_safety_events_track_id")
            batch_op.drop_column("track_id")
        if "safety_zone_id" in event_cols:
            batch_op.drop_index("ix_safety_events_safety_zone_id")
            batch_op.drop_column("safety_zone_id")
    if "safety_zones" in set(inspector.get_table_names()):
        op.drop_table("safety_zones")
