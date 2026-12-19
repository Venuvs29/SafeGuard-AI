from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

CameraStatusLiteral = Literal["online", "offline", "maintenance"]
SeverityLiteral = Literal["warning", "critical", "emergency"]
EventStatusLiteral = Literal["open", "acknowledged", "investigating", "resolved", "dismissed"]
VerificationStatusLiteral = Literal["verified", "pending", "expired"]


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------- Departments ----------
class DepartmentBase(BaseModel):
    department_code: str = Field(..., min_length=2, max_length=32)
    department_name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    status: Literal["active", "inactive"] = "active"


class DepartmentCreate(DepartmentBase):
    pass


class DepartmentUpdate(BaseModel):
    department_code: str | None = Field(default=None, min_length=2, max_length=32)
    department_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    status: Literal["active", "inactive"] | None = None


class DepartmentRead(DepartmentBase):
    id: int
    created_at: datetime
    zone_count: int = 0
    camera_count: int = 0
    online_camera_count: int = 0
    offline_camera_count: int = 0
    maintenance_camera_count: int = 0
    worker_count: int = 0
    open_event_count: int = 0
    safety_score: int = 100
    safety_status: Literal["safe", "warning", "critical", "emergency"] = "safe"

    model_config = ConfigDict(from_attributes=True)


# ---------- Zones ----------
class ZoneBase(BaseModel):
    zone_code: str = Field(..., min_length=2, max_length=32)
    zone_name: str = Field(..., min_length=2, max_length=120)
    department_id: int
    description: str = ""
    zone_type: str = Field(default="general", max_length=64)
    zone_configuration: dict[str, Any] = Field(default_factory=dict)


class ZoneCreate(ZoneBase):
    pass


class ZoneUpdate(BaseModel):
    zone_code: str | None = Field(default=None, min_length=2, max_length=32)
    zone_name: str | None = Field(default=None, min_length=2, max_length=120)
    department_id: int | None = None
    description: str | None = None
    zone_type: str | None = Field(default=None, max_length=64)
    zone_configuration: dict[str, Any] | None = None


class ZoneRead(ZoneBase):
    id: int
    department_name: str = ""
    camera_count: int = 0
    worker_count: int = 0
    required_ppe: list[str] = Field(default_factory=list)
    safety_status: Literal["safe", "warning", "critical", "emergency"] = "safe"
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Cameras ----------
class CameraBase(BaseModel):
    camera_code: str = Field(..., min_length=2, max_length=32)
    camera_name: str = Field(..., min_length=2, max_length=150)
    department_id: int
    zone_id: int
    camera_type: str = Field(default="placeholder", max_length=48)
    camera_source: str = Field(default="unconnected://placeholder", max_length=255)
    status: CameraStatusLiteral = "offline"


class CameraCreate(CameraBase):
    pass


class CameraUpdate(BaseModel):
    camera_code: str | None = Field(default=None, min_length=2, max_length=32)
    camera_name: str | None = Field(default=None, min_length=2, max_length=150)
    department_id: int | None = None
    zone_id: int | None = None
    camera_type: str | None = Field(default=None, max_length=48)
    camera_source: str | None = Field(default=None, max_length=255)
    status: CameraStatusLiteral | None = None


class CameraRead(CameraBase):
    id: int
    department_name: str = ""
    zone_name: str = ""
    worker_count: int = 0
    safety_status: Literal["safe", "warning", "critical", "emergency"] = "safe"
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- Tasks ----------
class TaskBase(BaseModel):
    task_name: str = Field(..., min_length=2, max_length=120)
    description: str = ""
    department_id: int
    status: Literal["active", "inactive"] = "active"


class TaskCreate(TaskBase):
    pass


class TaskUpdate(BaseModel):
    task_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    department_id: int | None = None
    status: Literal["active", "inactive"] | None = None


class TaskRead(TaskBase):
    id: int
    department_name: str = ""
    worker_count: int = 0

    model_config = ConfigDict(from_attributes=True)


# ---------- Workers ----------
class WorkerBase(BaseModel):
    worker_code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    department_id: int
    zone_id: int
    task_id: int | None = None
    qr_token: str | None = Field(default=None, max_length=64)
    verification_status: VerificationStatusLiteral = "pending"


class WorkerCreate(WorkerBase):
    pass


class WorkerUpdate(BaseModel):
    worker_code: str | None = Field(default=None, min_length=2, max_length=32)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    department_id: int | None = None
    zone_id: int | None = None
    task_id: int | None = None
    qr_token: str | None = Field(default=None, max_length=64)
    verification_status: VerificationStatusLiteral | None = None


class WorkerRead(BaseModel):
    id: int
    worker_code: str
    name: str
    department_id: int
    department_name: str = ""
    zone_id: int
    zone_name: str = ""
    task_id: int | None = None
    task_name: str = ""
    qr_token: str
    verification_status: VerificationStatusLiteral
    required_ppe: list[str] = Field(default_factory=list)
    safety_status: Literal["safe", "warning", "critical", "emergency"] = "safe"
    safety_score: int = 100
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------- PPE & Safety Rules ----------
class PpeRequirementRead(BaseModel):
    id: int
    task_id: int | None = None
    task_name: str | None = None
    zone_id: int | None = None
    zone_name: str | None = None
    ppe_type: str
    required: bool

    model_config = ConfigDict(from_attributes=True)


class SafetyRuleRead(BaseModel):
    id: int
    rule_name: str
    violation_type: str
    severity: SeverityLiteral
    deduction_points: int
    enabled: bool
    configuration: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class SafetyRuleUpdate(BaseModel):
    rule_name: str | None = Field(default=None, min_length=2, max_length=120)
    severity: SeverityLiteral | None = None
    deduction_points: int | None = Field(default=None, ge=0, le=100)
    enabled: bool | None = None
    configuration: dict[str, Any] | None = None


# ---------- Events & Alerts ----------
class SafetyEventCreate(BaseModel):
    worker_id: int | None = None
    camera_id: int | None = None
    department_id: int
    zone_id: int
    violation_type: str = Field(..., min_length=2, max_length=64)
    severity: SeverityLiteral = "warning"
    description: str = Field(..., min_length=3)
    status: EventStatusLiteral = "open"
    source_type: str = Field(default="manual_api", max_length=48)


class SafetyEventUpdate(BaseModel):
    severity: SeverityLiteral | None = None
    description: str | None = None
    status: EventStatusLiteral | None = None


class SafetyEventRead(BaseModel):
    id: int
    worker_id: int | None = None
    worker_code: str | None = None
    worker_name: str | None = None
    camera_id: int | None = None
    camera_code: str | None = None
    camera_name: str | None = None
    department_id: int
    department_name: str = ""
    zone_id: int
    zone_name: str = ""
    violation_type: str
    severity: SeverityLiteral
    description: str
    status: EventStatusLiteral
    source_type: str
    created_at: datetime
    resolved_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AlertRead(BaseModel):
    id: int
    event_id: int
    message: str
    alert_type: str
    acknowledged: bool
    created_at: datetime
    department_name: str = ""
    zone_name: str = ""
    violation_type: str = ""
    severity: str = "warning"

    model_config = ConfigDict(from_attributes=True)


# ---------- Dashboard ----------
class DashboardStatsRead(BaseModel):
    total_workers: int
    total_departments: int
    total_zones: int
    total_cameras: int
    online_cameras: int
    offline_cameras: int
    maintenance_cameras: int
    safety_score: int
    active_incidents: int
    resolved_incidents: int = 0
    dismissed_incidents: int = 0
    unacknowledged_alerts: int
    status_counts: dict[str, int]
    data_source: str = "sqlite_database"


class DepartmentStatsItem(BaseModel):
    department_id: int
    department_code: str
    department_name: str
    worker_count: int
    zone_count: int
    camera_count: int
    online_cameras: int
    offline_cameras: int
    maintenance_cameras: int
    total_events: int
    open_events: int
    resolved_events: int = 0
    dismissed_events: int = 0
    safety_score: int
    safety_status: Literal["safe", "warning", "critical", "emergency"]


class CameraStatsRead(BaseModel):
    total_cameras: int
    online_cameras: int
    offline_cameras: int
    maintenance_cameras: int
    by_department: list[dict[str, Any]]
