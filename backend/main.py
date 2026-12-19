import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import (
    activities,
    analytics,
    auth,
    cameras,
    dashboard,
    departments,
    events,
    health,
    incidents,
    ppe,
    safety,
    safety_zones,
    tasks,
    vision,
    workers,
    zones,
)
from app.core.config import Settings, get_settings
from app.core.crypto import is_cryptography_installed
from app.core.rate_limit import rate_limiter, resolve_rate_limit_rule
from app.core.security import (
    authenticate_request_headers,
    is_auth_required,
    is_role_authorized,
    load_configured_users,
    ticket_store,
)
from app.database.demo_loader import load_demo_snapshot
from app.database.session import Base, SessionLocal, engine
from app.models import entities  # noqa: F401
from app.services.camera_service import camera_manager, ws_hub

logger = logging.getLogger("worker_safety_ai")


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def validate_production_settings(settings: Settings) -> None:
    """Reject insecure production configurations at startup (fail fast)."""
    if settings.camera_credential_key and settings.camera_credential_key.strip():
        if not is_cryptography_installed():
            raise RuntimeError(
                "CAMERA_CREDENTIAL_KEY is configured, but 'cryptography' is not installed."
            )

    if settings.auth_secret_key and settings.auth_secret_key.strip():
        if len(settings.auth_secret_key.strip()) < 32:
            raise RuntimeError("AUTH_SECRET_KEY must be at least 32 characters long.")

    if settings.auth_users_json and settings.auth_users_json.strip():
        # Validates JSON structure, scrypt prefix, and allowed roles
        load_configured_users(settings)

    if not settings.is_production:
        return

    if not settings.cors_origin_list or "*" in settings.cors_origin_list:
        raise RuntimeError(
            "Unsafe production CORS_ORIGINS: explicit origin URLs are required (wildcard '*' is forbidden)."
        )
    if not settings.allowed_host_list or "*" in settings.allowed_host_list:
        raise RuntimeError(
            "Unsafe production ALLOWED_HOSTS: explicit hostnames are required (wildcard '*' is forbidden)."
        )
    if not settings.auth_configured:
        raise RuntimeError(
            "Production startup blocked: configure AUTH_SECRET_KEY (min 32 chars) + AUTH_USERS_JSON, "
            "or a strong API_KEY (min 16 chars)."
        )
    if settings.api_key and settings.api_key.strip() and len(settings.api_key.strip()) < 16:
        raise RuntimeError("Production API_KEY must be at least 16 characters long.")
    if not settings.camera_credential_key or not settings.camera_credential_key.strip():
        logger.warning(
            "SECURITY WARNING: CAMERA_CREDENTIAL_KEY is unset in production; "
            "RTSP credentials saved in the DB will not be encrypted at rest."
        )
    if settings.require_shared_security_store and not (settings.redis_url and settings.redis_url.strip()):
        raise RuntimeError(
            "REQUIRE_SHARED_SECURITY_STORE is enabled, but REDIS_URL is not configured. "
            "Configure Redis or disable multi-worker shared storage requirement."
        )
    if settings.database_url.startswith("sqlite"):
        logger.warning(
            "DATABASE WARNING: SQLite is active in production mode. "
            "Use PostgreSQL for multi-user or horizontally scaled deployments."
        )


def _client_ip_for_rate_limit(request: Request) -> str:
    return request.client.host if request.client and request.client.host else "unknown"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    _configure_logging(settings.log_level)
    validate_production_settings(settings)

    Base.metadata.create_all(bind=engine)
    if settings.auto_load_demo_data:
        _db = SessionLocal()
        try:
            load_demo_snapshot(_db, only_if_empty=True)
        finally:
            _db.close()
    ws_hub.set_event_loop(asyncio.get_running_loop())
    logger.info("Worker Safety AI Backend started (environment=%s)", settings.environment)
    try:
        yield
    finally:
        # Release all active OpenCV capture sessions cleanly on server stop/restart
        camera_manager.stop_all()
        logger.info("Worker Safety AI Backend stopped cleanly.")


def create_app() -> FastAPI:
    settings = get_settings()
    validate_production_settings(settings)

    docs_enabled = (not settings.is_production) or settings.enable_docs_in_production
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Worker Safety AI REST & WebSocket API: department/zone/camera management, "
            "YOLOv8 person detection, ByteTrack tracking, polygon safety zones, "
            "unsafe activity detection, automatic incidents & in-app alerts, "
            "and database-backed analytics with CSV/Excel/PDF exports."
        ),
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.allowed_host_list or ["localhost", "127.0.0.1"],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
        expose_headers=["Content-Disposition"],
    )

    @app.middleware("http")
    async def security_and_api_key_middleware(request: Request, call_next):
        cfg = get_settings()
        path = request.url.path

        # 1. Process-local rate limiting on sensitive endpoints (never blocks MJPEG/WS/inference frames)
        rl_rule = resolve_rate_limit_rule(request.method, path, cfg)
        if rl_rule is not None:
            bucket, limit = rl_rule
            allowed, retry_after = rate_limiter.check(bucket, _client_ip_for_rate_limit(request), limit)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please try again shortly."},
                    headers={"Retry-After": str(retry_after)},
                )

        # 2. Authentication enforcement for /api/* (except public health & login/status endpoints)
        public_paths = {"/api/health", "/api/auth/login", "/api/auth/status"}
        if request.method != "OPTIONS" and path.startswith("/api/") and path not in public_paths:
            user = authenticate_request_headers(
                request.headers.get("Authorization"),
                request.headers.get("X-API-Key"),
                cfg,
            )
            # Allow short-lived single-use stream ticket strictly on MJPEG stream endpoint
            if user is None and request.method == "GET" and path.startswith("/api/cameras/") and path.endswith("/stream"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[2].isdigit():
                    cam_id = int(parts[2])
                    ticket = request.query_params.get("ticket", "")
                    if ticket:
                        user = ticket_store.consume(ticket, camera_id=cam_id, purpose="stream")

            if user is not None:
                request.state.user = user
                # Enforce backend RBAC matrix on authenticated requests
                if not is_role_authorized(user.role, request.method, path):
                    return JSONResponse(
                        status_code=403,
                        content={
                            "detail": f"Role '{user.role}' is not authorized to perform {request.method} {path}."
                        },
                    )
            elif is_auth_required(cfg):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required. Provide a valid Bearer token or X-API-Key."},
                    headers={"WWW-Authenticate": "Bearer"},
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        if path.startswith("/api/"):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if path.startswith("/api/auth/"):
            response.headers.setdefault("Cache-Control", "no-store")
        # HSTS only when served over HTTPS (directly or via trusted proxy)
        proto = request.url.scheme.lower()
        if cfg.trust_proxy_proto:
            fwd_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
            if fwd_proto:
                proto = fwd_proto
        if proto == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        if get_settings().is_production:
            return JSONResponse(
                status_code=500,
                content={"detail": "An internal server error occurred."},
            )
        return JSONResponse(
            status_code=500,
            content={"detail": f"Internal server error: {type(exc).__name__}"},
        )

    api_prefix = "/api"
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(departments.router, prefix=api_prefix)
    app.include_router(zones.router, prefix=api_prefix)
    app.include_router(cameras.router, prefix=api_prefix)
    app.include_router(vision.router, prefix=api_prefix)
    app.include_router(ppe.router, prefix=api_prefix)
    app.include_router(safety_zones.router, prefix=api_prefix)
    app.include_router(activities.router, prefix=api_prefix)
    app.include_router(workers.router, prefix=api_prefix)
    app.include_router(tasks.router, prefix=api_prefix)
    app.include_router(safety.router, prefix=api_prefix)
    app.include_router(events.router, prefix=api_prefix)
    app.include_router(incidents.router, prefix=api_prefix)
    app.include_router(analytics.router, prefix=api_prefix)
    app.include_router(dashboard.router, prefix=api_prefix)
    return app


app = create_app()
