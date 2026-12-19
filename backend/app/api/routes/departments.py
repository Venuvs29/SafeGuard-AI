from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Department
from app.schemas.safety import (
    DepartmentCreate,
    DepartmentRead,
    DepartmentUpdate,
    PaginatedResponse,
)
from app.services.safety_service import get_department_or_404, get_rule_map, serialize_department

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.get("", response_model=PaginatedResponse[DepartmentRead])
def list_departments(
    search: str | None = Query(default=None),
    dept_status: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Department)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Department.department_name.ilike(like),
                Department.department_code.ilike(like),
                Department.description.ilike(like),
            )
        )
    if dept_status:
        stmt = stmt.where(Department.status == dept_status)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Department.id.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    rule_map = get_rule_map(db)
    return {
        "items": [serialize_department(db, dept, rule_map) for dept in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
def create_department(payload: DepartmentCreate, db: Session = Depends(get_db)):
    dept = Department(
        department_code=payload.department_code.strip().upper(),
        department_name=payload.department_name.strip(),
        description=payload.description.strip(),
        status=payload.status,
    )
    db.add(dept)
    try:
        db.commit()
        db.refresh(dept)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Department code or name already exists.",
        ) from exc
    return serialize_department(db, dept)


@router.put("/{department_id}", response_model=DepartmentRead)
def update_department(department_id: int, payload: DepartmentUpdate, db: Session = Depends(get_db)):
    dept = get_department_or_404(db, department_id)
    data = payload.model_dump(exclude_unset=True)
    if "department_code" in data and data["department_code"] is not None:
        dept.department_code = data["department_code"].strip().upper()
    if "department_name" in data and data["department_name"] is not None:
        dept.department_name = data["department_name"].strip()
    if "description" in data and data["description"] is not None:
        dept.description = data["description"].strip()
    if "status" in data and data["status"] is not None:
        dept.status = data["status"]
    try:
        db.commit()
        db.refresh(dept)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Department code or name conflicts with an existing record.",
        ) from exc
    return serialize_department(db, dept)


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: int, db: Session = Depends(get_db)):
    dept = get_department_or_404(db, department_id)
    try:
        db.delete(dept)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete department while cameras, workers, tasks, or events reference it.",
        ) from exc
