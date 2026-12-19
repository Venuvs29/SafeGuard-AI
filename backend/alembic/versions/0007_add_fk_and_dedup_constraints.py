"""Add safety_events.safety_zone_id FK and partial unique source dedup_key index (Batch 1)

Revision ID: 0007_add_fk_and_dedup_constraints
Revises: 0006_add_incident_workflow_fields
Create Date: 2026-12-19 01:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_add_fk_and_dedup_constraints"
down_revision: Union[str, None] = "0006_add_incident_workflow_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_safety_events_safety_zone_id_safety_zones"
UQ_DEDUP_INDEX = "uq_safety_events_source_dedup_key"
SOURCE_DEDUP_PREDICATE = "dedup_key IS NOT NULL AND dedup_key LIKE 'src:%'"


def _has_safety_zone_fk(inspector: sa.Inspector) -> bool:
    for fk in inspector.get_foreign_keys("safety_events"):
        if (
            fk.get("referred_table") == "safety_zones"
            and fk.get("constrained_columns") == ["safety_zone_id"]
        ):
            return True
    return False


def _has_index(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx.get("name") == index_name for idx in inspector.get_indexes(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "safety_events" not in tables or "safety_zones" not in tables:
        return

    # Null out any orphaned safety_zone_id pointers so FK creation cannot fail
    bind.execute(
        sa.text(
            "UPDATE safety_events SET safety_zone_id = NULL "
            "WHERE safety_zone_id IS NOT NULL "
            "AND safety_zone_id NOT IN (SELECT id FROM safety_zones)"
        )
    )

    if not _has_safety_zone_fk(inspector):
        with op.batch_alter_table("safety_events") as batch_op:
            batch_op.create_foreign_key(
                FK_NAME,
                "safety_zones",
                ["safety_zone_id"],
                ["id"],
                ondelete="SET NULL",
            )

    # Re-inspect after batch table rebuild (SQLite recreates the table)
    inspector = sa.inspect(bind)
    if not _has_index(inspector, "safety_events", UQ_DEDUP_INDEX):
        dup_rows = bind.execute(
            sa.text(
                "SELECT dedup_key, COUNT(*) AS cnt FROM safety_events "
                "WHERE dedup_key IS NOT NULL AND dedup_key LIKE 'src:%' "
                "GROUP BY dedup_key HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if dup_rows:
            sample = ", ".join(str(r[0]) for r in dup_rows[:5])
            raise RuntimeError(
                "Cannot create unique source dedup index; duplicate src:* dedup_key rows exist: "
                f"{sample}. Resolve duplicates manually before upgrading."
            )

        op.create_index(
            UQ_DEDUP_INDEX,
            "safety_events",
            ["dedup_key"],
            unique=True,
            sqlite_where=sa.text(SOURCE_DEDUP_PREDICATE),
            postgresql_where=sa.text(SOURCE_DEDUP_PREDICATE),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "safety_events" not in set(inspector.get_table_names()):
        return

    if _has_index(inspector, "safety_events", UQ_DEDUP_INDEX):
        op.drop_index(UQ_DEDUP_INDEX, table_name="safety_events")

    inspector = sa.inspect(bind)
    named_fk = next(
        (fk for fk in inspector.get_foreign_keys("safety_events") if fk.get("name") == FK_NAME),
        None,
    )
    if named_fk is not None:
        with op.batch_alter_table("safety_events") as batch_op:
            batch_op.drop_constraint(FK_NAME, type_="foreignkey")
