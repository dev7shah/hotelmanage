from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.ai.extractor import ExtractionProviderError
from app.api.deps import get_extractor, get_rate_limiter
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.seed import reset_and_seed

REVIEWER_KEY = "test-reviewer-key-" * 3
BOOKING_KEY = "test-booking-key-" * 3
settings = get_settings()
test_engine = create_engine(settings.normalized_test_database_url, pool_pre_ping=True, future=True)
TestSessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(scope="session")
def migrated_test_db() -> None:
    live = make_url(settings.normalized_database_url)
    test = test_engine.url
    if (live.host, live.port or 5432, live.database) == (
        test.host,
        test.port or 5432,
        test.database,
    ):
        pytest.fail(
            "TEST_DATABASE_URL must point to a separate database before resetting fixtures."
        )

    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    with test_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


@pytest.fixture
def db_session(migrated_test_db: None) -> Generator[Session, None, None]:
    get_rate_limiter().reset()
    with TestSessionLocal() as session:
        with session.begin():
            reset_and_seed(session)
        yield session


@pytest.fixture
def client(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        with TestSessionLocal() as session:
            yield session

    class OfflineExtractor:
        def extract(self, message: str) -> None:
            raise ExtractionProviderError("External AI is disabled in integration tests")

    previous = app.dependency_overrides.copy()
    monkeypatch.setattr(settings, "reviewer_key", SecretStr(REVIEWER_KEY))
    monkeypatch.setattr(settings, "booking_event_key", SecretStr(BOOKING_KEY))
    monkeypatch.setattr(settings, "demo_reset_enabled", True)
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_extractor] = OfflineExtractor
    try:
        with TestClient(app, headers={"Authorization": f"Bearer {REVIEWER_KEY}"}) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
