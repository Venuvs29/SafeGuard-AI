"""Add incident workflow & alert read-status fields (Step 4.5)

Revision ID: 0006_add_incident_workflow_fields
Revises: 0005_add_unsafe_activity_tables
Create Date: 2026-12-19 00:17:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_add_incident_workflow_fields"
down_revision: Union[str, None] = "0005_add_unsafe_activity_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    ev_cols = {col["name"] for col in inspector.get_columns("safety_events")}
    with op.batch_alter_table("safety_events") as batch_op:
        if "title" not in ev_cols:
            batch_op.add_column(sa.Column("title", sa.String(length=200), nullable=True))
        if "category" not in ev_cols:
            batch_op.add_column(sa.Column("category", sa.String(length=64), nullable=True))
            batch_op.create_index("ix_safety_events_category", ["category"])
        if "confidence" not in ev_cols:
            batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        if "dedup_key" not in ev_cols:
            batch_op.add_column(sa.Column("dedup_key", sa.String(length=160), nullable=True))
            batch_op.create_index("ix_safety_events_dedup_key", ["dedup_key"])
        if "dismissal_reason" not in ev_cols:
            batch_op.add_column(sa.Column("dismissal_reason", sa.Text(), nullable=True))
        if "status_history" not in ev_cols:
            batch_op.add_column(sa.Column("status_history", sa.JSON(), nullable=True))
        if "acknowledged_at" not in ev_cols:
            batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))

    alert_cols = {col["name"] for col in inspector.get_columns("alerts")}
    with op.batch_alter_table("alerts") as batch_op:
        if "title" not in alert_cols:
            batch_op.add_column(sa.Column("title", sa.String(length=200), nullable=True))
        if "is_read" not in alert_cols:
            batch_op.add_column(sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()))
            batch_op.create_index("ix_alerts_is_read", ["is_read"])
        if "read_at" not in alert_cols:
            batch_op.add_column(sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
        if "acknowledged_at" not in alert_cols:
            batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    alert_cols = {col["name"] for col in inspector.get_columns("alerts")}
    with op.batch_alter_table("alerts") as batch_op:
        if "acknowledged_at" in alert_cols:
            batch_op.drop_column("acknowledged_at")
        if "read_at" in alert_cols:
            batch_op.drop_column("read_at")
        if "is_read" in alert_cols:
            batch_op.drop_index("ix_alerts_is_read")
            batch_op.drop_column("is_read")
        if "title" in alert_cols:
            batch_op.drop_column("title")

    ev_cols = {col["name"] for col in inspector.get_columns("safety_events")}
    with op.batch_alter_table("safety_events") as batch_op:
        if "acknowledged_at" in ev_cols:
            batch_op.drop_column("acknowledged_at")
        if "status_history" in ev_cols:
            batch_op.drop_column("status_history")
        if "dismissal_reason" in ev_cols:
            batch_op.drop_column("dismissal_reason")
        if "dedup_key" in ev_cols:
            batch_op.drop_index("ix_safety_events_dedup_key")
            batch_op.drop_column("dedup_key")
        if "confidence" in ev_cols:
            batch_op.drop_column("confidence")
        if "category" in ev_cols:
            batch_op.drop_index("ix_safety_events_category")
            batch_op.drop_column("category")
        if "title" in ev_cols:
            batch_op.drop_column("title")
