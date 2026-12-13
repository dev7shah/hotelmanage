from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_rate_limiter
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.seed import reset_and_seed

settings = get_settings()
test_engine = create_engine(settings.normalized_test_database_url, pool_pre_ping=True, future=True)
TestSessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    get_rate_limiter().reset()
    with TestSessionLocal() as session:
        with session.begin():
            reset_and_seed(session)
        yield session


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
