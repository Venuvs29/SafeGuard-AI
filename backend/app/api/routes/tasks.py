from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Department, Task, Worker
from app.schemas.safety import PaginatedResponse, TaskCreate, TaskRead, TaskUpdate
from app.services.safety_service import get_department_or_404

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def _serialize_task(db: Session, task: Task) -> dict:
    dept = db.get(Department, task.department_id)
    worker_count = db.scalar(select(func.count(Worker.id)).where(Worker.task_id == task.id)) or 0
    return {
        "id": task.id,
        "task_name": task.task_name,
        "description": task.description,
        "department_id": task.department_id,
        "department_name": dept.department_name if dept else "",
        "status": task.status,
        "worker_count": worker_count,
    }


@router.get("", response_model=PaginatedResponse[TaskRead])
def list_tasks(
    department_id: int | None = Query(default=None),
    task_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Task)
    if department_id is not None:
        stmt = stmt.where(Task.department_id == department_id)
    if task_status:
        stmt = stmt.where(Task.status == task_status)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Task.task_name.ilike(like), Task.description.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Task.department_id.asc(), Task.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_serialize_task(db, t) for t in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    get_department_or_404(db, payload.department_id)
    task = Task(
        task_name=payload.task_name.strip(),
        description=payload.description.strip(),
        department_id=payload.department_id,
        status=payload.status,
    )
    db.add(task)
    try:
        db.commit()
        db.refresh(task)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task name already exists in this department.",
        ) from exc
    return _serialize_task(db, task)


@router.put("/{task_id}", response_model=TaskRead)
def update_task(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task {task_id} not found.")
    data = payload.model_dump(exclude_unset=True)
    if "department_id" in data and data["department_id"] is not None:
        get_department_or_404(db, data["department_id"])
        task.department_id = data["department_id"]
    if "task_name" in data and data["task_name"] is not None:
        task.task_name = data["task_name"].strip()
    if "description" in data and data["description"] is not None:
        task.description = data["description"].strip()
    if "status" in data and data["status"] is not None:
        task.status = data["status"]
    try:
        db.commit()
        db.refresh(task)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task name conflicts with another task in this department.",
        ) from exc
    return _serialize_task(db, task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task {task_id} not found.")
    db.delete(task)
    db.commit()
