from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BoundingBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    height: float


class DetectionResultItem(BaseModel):
    detection_id: int | None = None
    track_id: int | None = None
    class_name: str
    confidence: float
    bounding_box: BoundingBox
    detected_at: datetime


class ActiveTrackItem(BaseModel):
    track_id: int
    class_name: str = "person"
    confidence: float
    bounding_box: BoundingBox
    frames_seen: int
    status: str = "active"
    first_seen_at: str
    last_seen_at: str


class PpeDetectionResultItem(BaseModel):
    ppe_type: str
    raw_class_name: str
    confidence: float
    bounding_box: BoundingBox
    track_id: int | None = None
    association_status: str
    association_score: float


class PersonPpeComplianceItem(BaseModel):
    track_id: int | None = None
    helmet_status: str
    safety_vest_status: str
    overall_status: str
    helmet_confidence: float | None = None
    safety_vest_confidence: float | None = None
    notes: str
    # Full 4-PPE structured breakdown (optional defaulted for backward compatibility)
    gloves_status: str = "model_unavailable"
    shoes_status: str = "model_unavailable"
    reflective_jacket_status: str = "model_unavailable"
    gloves_confidence: float | None = None
    shoes_confidence: float | None = None
    reflective_jacket_confidence: float | None = None
    items: dict[str, Any] = Field(default_factory=dict)
    confirmed_violations: list[str] = Field(default_factory=list)
    visibility_status: str = "unknown"
    camera_id: int | None = None
    timestamp: str | None = None


class InferenceSafetyZoneItem(BaseModel):
    id: int
    name: str
    zone_type: str
    severity: str
    polygon_points: list[dict[str, float]]
    active: bool


class InferenceZoneEventItem(BaseModel):
    event_id: int
    safety_zone_id: int
    safety_zone_name: str
    zone_type: str
    camera_id: int
    camera_code: str
    track_id: int
    event_type: str
    severity: str
    description: str
    created_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class InferenceActivityItem(BaseModel):
    id: int | None = None
    camera_id: int
    track_id: int | None = None
    activity_type: str
    severity: str
    confidence: float
    verification_status: str
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)
    detected_at: str
    persisted: bool = False


class InferenceResponse(BaseModel):
    camera_id: int
    camera_code: str
    model_name: str
    device: str
    worker_count: int
    detection_count: int
    tracking_enabled: bool = False
    tracker_name: str = "bytetrack"
    session_id: str | None = None
    active_person_count: int = 0
    unique_person_count: int = 0
    active_tracks: list[ActiveTrackItem] = Field(default_factory=list)
    persisted_detection_count: int = 0
    # Step 4.2: Separate custom PPE model fields (honest pending/unavailable state when unset)
    ppe_status: str = "pending"
    ppe_model_name: str | None = None
    ppe_detections: list[PpeDetectionResultItem] = Field(default_factory=list)
    person_ppe_compliance: list[PersonPpeComplianceItem] = Field(default_factory=list)
    # Step 4.3: Camera-scoped polygon safety zone monitoring results
    safety_zones: list[InferenceSafetyZoneItem] = Field(default_factory=list)
    zone_occupants: dict[str, list[int]] = Field(default_factory=dict)
    zone_events: list[InferenceZoneEventItem] = Field(default_factory=list)
    # Step 4.4: Unsafe activity detection results (strictly honest capability status)
    activity_detections: list[InferenceActivityItem] = Field(default_factory=list)
    detections: list[DetectionResultItem]
    frame_width: int
    frame_height: int
    frame_timestamp: datetime
    processing_time_ms: float
    supported_classes: list[str]
    unsupported_classes: list[str]


class ModelInfoResponse(BaseModel):
    loaded: bool
    model_path: str
    device: str
    img_size: int
    default_conf: float
    target_classes: list[str]
    model_classes: list[str]
    supported_target_classes: list[str]
    unsupported_target_classes: list[str]
    error: str | None = None


class StoredDetectionRead(BaseModel):
    id: int
    camera_id: int
    worker_id: int | None = None
    track_id: int | None = None
    class_name: str
    confidence: float
    bounding_box: dict[str, Any] = Field(default_factory=dict)
    detected_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StoredPersonTrackRead(BaseModel):
    id: int
    camera_id: int
    session_id: str
    track_id: int
    class_name: str
    last_confidence: float
    last_bounding_box: dict[str, Any] = Field(default_factory=dict)
    frame_count: int
    status: str
    first_seen_at: datetime
    last_seen_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CameraTracksResponse(BaseModel):
    camera_id: int
    camera_code: str
    tracker_name: str = "bytetrack"
    session_id: str | None = None
    active_track_count: int
    unique_person_count: int
    active_tracks: list[ActiveTrackItem] = Field(default_factory=list)
    stored_tracks: list[StoredPersonTrackRead] = Field(default_factory=list)


class CameraStartRequest(BaseModel):
    source_override: str | None = None
    width: int | None = Field(default=None, ge=160, le=1920)
    height: int | None = Field(default=None, ge=120, le=1080)
    inference_fps: float | None = Field(default=None, ge=0.2, le=15.0)
    run_inference: bool = True


class CameraSessionStatus(BaseModel):
    camera_id: int
    camera_code: str
    active: bool
    connection_status: str
    inference_status: str
    source_type: str
    source_masked: str
    target_fps: float
    frame_width: int
    frame_height: int
    last_worker_count: int
    last_detection_count: int
    last_unique_person_count: int = 0
    active_track_count: int = 0
    tracker_name: str = "bytetrack"
    tracking_session_id: str | None = None
    last_processing_time_ms: float
    last_frame_at: datetime | None = None
    last_error: str | None = None
    unsupported_classes: list[str] = Field(default_factory=list)
