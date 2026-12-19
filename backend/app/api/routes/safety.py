from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import PpeRequirement, SafetyRule, Task, Zone
from app.schemas.safety import PpeRequirementRead, SafetyRuleRead, SafetyRuleUpdate

router = APIRouter(tags=["Safety Rules & PPE"])


@router.get("/safety-rules", response_model=list[SafetyRuleRead])
def list_safety_rules(db: Session = Depends(get_db)):
    return list(db.scalars(select(SafetyRule).order_by(SafetyRule.id.asc())).all())


@router.put("/safety-rules/{rule_id}", response_model=SafetyRuleRead)
def update_safety_rule(rule_id: int, payload: SafetyRuleUpdate, db: Session = Depends(get_db)):
    rule = db.get(SafetyRule, rule_id)
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Safety rule {rule_id} not found.")
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is not None:
            setattr(rule, key, value)
    db.commit()
    db.refresh(rule)
    return rule


@router.get("/ppe-requirements", response_model=list[PpeRequirementRead])
def list_ppe_requirements(
    zone_id: int | None = Query(default=None),
    task_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = select(PpeRequirement)
    if zone_id is not None:
        stmt = stmt.where(PpeRequirement.zone_id == zone_id)
    if task_id is not None:
        stmt = stmt.where(PpeRequirement.task_id == task_id)
    rows = db.scalars(stmt.order_by(PpeRequirement.id.asc())).all()
    items = []
    for row in rows:
        zone = db.get(Zone, row.zone_id) if row.zone_id else None
        task = db.get(Task, row.task_id) if row.task_id else None
        items.append(
            {
                "id": row.id,
                "task_id": row.task_id,
                "task_name": task.task_name if task else None,
                "zone_id": row.zone_id,
                "zone_name": zone.zone_name if zone else None,
                "ppe_type": row.ppe_type,
                "required": row.required,
            }
        )
    return items
