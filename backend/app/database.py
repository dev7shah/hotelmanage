from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

DEMO_RESET_LOCK_ID = 72839104


class Base(DeclarativeBase):
    pass


settings = get_settings()

engine = create_engine(
    settings.normalized_database_url,
    pool_pre_ping=True,
    hide_parameters=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a synchronous database session and ensure cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
