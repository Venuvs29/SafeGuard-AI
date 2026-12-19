"""Add track_id on detections and person_tracks summary table

Revision ID: 0002_add_tracking_tables
Revises: 0001_initial_schema
Create Date: 2026-12-18 23:36:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_add_tracking_tables"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    det_cols = {col["name"] for col in inspector.get_columns("detections")}
    if "track_id" not in det_cols:
        with op.batch_alter_table("detections") as batch_op:
            batch_op.add_column(sa.Column("track_id", sa.Integer(), nullable=True))
            batch_op.create_index("ix_detections_track_id", ["track_id"])

    existing_tables = set(inspector.get_table_names())
    if "person_tracks" not in existing_tables:
        op.create_table(
            "person_tracks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("camera_id", sa.Integer(), sa.ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False),
            sa.Column("session_id", sa.String(length=64), nullable=False),
            sa.Column("track_id", sa.Integer(), nullable=False),
            sa.Column("class_name", sa.String(length=32), nullable=False),
            sa.Column("last_confidence", sa.Float(), nullable=False),
            sa.Column("last_bounding_box", sa.JSON(), nullable=False),
            sa.Column("frame_count", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("camera_id", "session_id", "track_id", name="uq_person_tracks_cam_session_track"),
        )
        op.create_index("ix_person_tracks_id", "person_tracks", ["id"])
        op.create_index("ix_person_tracks_camera_id", "person_tracks", ["camera_id"])
        op.create_index("ix_person_tracks_session_id", "person_tracks", ["session_id"])
        op.create_index("ix_person_tracks_track_id", "person_tracks", ["track_id"])
        op.create_index("ix_person_tracks_status", "person_tracks", ["status"])
        op.create_index("ix_person_tracks_cam_status", "person_tracks", ["camera_id", "status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "person_tracks" in set(inspector.get_table_names()):
        op.drop_table("person_tracks")
    det_cols = {col["name"] for col in inspector.get_columns("detections")}
    if "track_id" in det_cols:
        with op.batch_alter_table("detections") as batch_op:
            batch_op.drop_index("ix_detections_track_id")
            batch_op.drop_column("track_id")
