from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Worker Safety AI Backend"
    environment: str = "development"  # development | staging | production
    log_level: str = "INFO"
    database_url: str = "sqlite:///./worker_safety.db"
    # CORS & Host Security (explicit origins only in production — NEVER '*')
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_hosts: str = "localhost,127.0.0.1,testserver"
    enable_docs_in_production: bool = False
    trust_proxy_proto: bool = False

    # Batch 2: Authentication (NO default passwords, NO hardcoded secrets!)
    # Production forces auth ON and fails fast if neither token auth nor API_KEY is configured.
    auth_enabled: bool = False
    auth_secret_key: str | None = None  # Min 32 chars when using token auth
    auth_users_json: str | None = None  # JSON array of {username, password_hash (scrypt$), role}
    auth_access_token_minutes: int = 60
    ws_ticket_ttl_seconds: int = 30

    # Optional service-to-service API key (accepted via X-API-Key header).
    api_key: str | None = None

    # Batch 2 / 2.1: Camera SSRF & Credential Protection
    # Comma-separated hostnames, IPs, or CIDRs explicitly authorized for RTSP/RTSPS cameras
    # (e.g. "192.168.1.0/24,10.0.10.0/24,cam01.plant.local").
    camera_allowed_rtsp_hosts: str = ""
    camera_allow_private_rtsp: bool = False
    camera_allow_source_override: bool = False
    # Optional Fernet key (requires `cryptography` package) for encrypting camera URLs with creds at rest.
    camera_credential_key: str | None = None
    require_camera_encryption: bool = False

    # Batch 2.1: Multi-worker shared storage evaluation settings (process-local by default)
    redis_url: str | None = None
    require_shared_security_store: bool = False

    # Batch 2: Process-local sliding-window rate limits (requests per minute per client IP)
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 10
    rate_limit_camera_control_per_minute: int = 20
    rate_limit_camera_config_per_minute: int = 30
    rate_limit_incident_create_per_minute: int = 60
    rate_limit_export_per_minute: int = 15

    # Optional startup loader for the non-sensitive college demo snapshot JSON
    # (only populates an empty database; never overwrites existing records).
    auto_load_demo_data: bool = False

    # Upload validation limits
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB max per frame upload

    # Step 3: AI & Camera configuration
    yolo_model_path: str = "yolov8n.pt"
    yolo_device: str = "cpu"
    yolo_conf_threshold: float = 0.25
    yolo_img_size: int = 416
    camera_capture_width: int = 640
    camera_capture_height: int = 480
    inference_fps: float = 2.0

    # Step 4.1: ByteTrack person tracking configuration
    tracking_enabled: bool = True
    tracking_high_thresh: float = 0.25
    tracking_low_thresh: float = 0.1
    tracking_new_thresh: float = 0.25
    tracking_buffer: int = 30
    tracking_match_thresh: float = 0.8
    tracking_db_log_interval_seconds: float = 5.0

    # Step 4.2+: Separate custom-trained 4-PPE / 9-class YOLO model configuration
    ppe_model_path: str | None = None
    ppe_device: str | None = None
    ppe_conf_threshold: float = 0.35
    ppe_img_size: int = 416
    ppe_assoc_min_containment: float = 0.55
    ppe_assoc_uncertain_margin: float = 0.30
    ppe_compliance_event_cooldown_seconds: float = 15.0
    ppe_confirm_frames: int = 3
    ppe_inference_every_n_frames: int = 1
    ppe_require_explicit_negative: bool = False

    # Step 4.3: Safety Zone Monitoring cooldown / debounce
    zone_event_cooldown_seconds: float = 10.0

    # Step 4.5: Automatic Incidents & Alerts cooldown
    incident_cooldown_seconds: float = 30.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def camera_allowed_rtsp_host_list(self) -> list[str]:
        return [h.strip() for h in self.camera_allowed_rtsp_hosts.split(",") if h.strip()]

    @property
    def auth_configured(self) -> bool:
        has_api_key = bool(self.api_key and self.api_key.strip())
        has_token = bool(
            self.auth_secret_key
            and len(self.auth_secret_key.strip()) >= 32
            and self.auth_users_json
            and self.auth_users_json.strip()
        )
        return has_api_key or has_token


@lru_cache
def get_settings() -> Settings:
    return Settings()
