from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "status": "ok",
        "version": "1.0.0",
        "service": settings.app_name,
        "environment": settings.environment,
        "database": "connected",
        "ai_modules": "yolov8_bytetrack_zones_activities_incidents_analytics",
    }
