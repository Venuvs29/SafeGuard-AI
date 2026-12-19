"""Authentication & short-lived WebSocket/stream ticket routes (Batch 2)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    auth_status_summary,
    authenticate_credentials,
    authenticate_request_headers,
    create_access_token,
    is_auth_required,
    ticket_store,
)
from app.database.session import get_db
from app.models.entities import Camera

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class WsTicketRequest(BaseModel):
    camera_id: int = Field(..., ge=1)
    purpose: Literal["ws", "stream"] = "ws"


@router.get("/status")
def get_auth_status():
    return auth_status_summary()


@router.post("/login")
def login(payload: LoginRequest):
    settings = get_settings()
    user = authenticate_credentials(payload.username, payload.password, settings)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    try:
        token, expires_in = create_access_token(user.username, user.role, settings)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": {"username": user.username, "role": user.role},
    }


@router.get("/me")
def get_current_user(request: Request):
    settings = get_settings()
    user = getattr(request.state, "user", None)
    if user is None:
        user = authenticate_request_headers(
            request.headers.get("Authorization"),
            request.headers.get("X-API-Key"),
            settings,
        )
    if user is None:
        if not is_auth_required(settings):
            return {
                "auth_required": False,
                "username": "local-dev",
                "role": "admin",
                "auth_method": "local_dev",
            }
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return {
        "auth_required": is_auth_required(settings),
        "username": user.username,
        "role": user.role,
        "auth_method": user.auth_method,
    }


@router.post("/logout")
def logout():
    return {"logged_out": True}


@router.post("/ws-ticket")
def issue_stream_ticket(payload: WsTicketRequest, request: Request, db: Session = Depends(get_db)):
    cam = db.get(Camera, payload.camera_id)
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Camera {payload.camera_id} not found.")
    settings = get_settings()
    user = getattr(request.state, "user", None)
    if user is None:
        user = authenticate_request_headers(
            request.headers.get("Authorization"),
            request.headers.get("X-API-Key"),
            settings,
        )
    if user is None:
        if is_auth_required(settings):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
        username, role = "local-dev", "admin"
    else:
        username, role = user.username, user.role

    ticket, ttl = ticket_store.issue(
        username=username,
        role=role,
        camera_id=cam.id,
        purpose=payload.purpose,
        ttl_seconds=settings.ws_ticket_ttl_seconds,
    )
    return {
        "ticket": ticket,
        "expires_in": ttl,
        "camera_id": cam.id,
        "purpose": payload.purpose,
    }
