from collections.abc import Generator
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.services.camera_service import camera_manager
from main import create_app


def _forbid_production_session():
    raise RuntimeError(
        "Test attempted to open the production SQLite SessionLocal() directly. "
        "Use the `client` fixture or override camera_manager.set_session_factory()."
    )


@pytest.fixture(autouse=True)
def _block_live_camera_session_db(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Guarantee pytest can never fall back to backend/worker_safety.db via camera_manager."""
    import app.services.camera_service as camera_service_module
    from app.core.rate_limit import rate_limiter

    rate_limiter.reset()
    prev_factory = camera_manager._session_factory
    monkeypatch.setattr(camera_service_module, "SessionLocal", _forbid_production_session)
    try:
        yield
    finally:
        rate_limiter.reset()
        camera_manager.set_session_factory(prev_factory)


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_worker_safety.db"


@pytest.fixture()
def client(test_db_path: Path) -> Generator[TestClient, None, None]:
    engine = create_engine(
        f"sqlite:///{test_db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        seed_database(db)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_factory = camera_manager._session_factory
    camera_manager.set_session_factory(TestingSessionLocal)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        camera_manager.set_session_factory(prev_factory)
        app.dependency_overrides.clear()
        engine.dispose()
