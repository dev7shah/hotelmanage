from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Cleaner, Room
from app.schemas import DemoResetOut
from app.seed import reset_and_seed


def reset_demo_data(db: Session) -> DemoResetOut:
    """Restore seeded fictional hotel state inside one database transaction."""
    with db.begin():
        reset_and_seed(db)
        rooms_seeded = db.scalar(select(func.count(Room.id))) or 0
        cleaners_seeded = db.scalar(select(func.count(Cleaner.id))) or 0
        return DemoResetOut(
            rooms_seeded=rooms_seeded,
            cleaners_seeded=cleaners_seeded,
            reset_at=datetime.now(UTC),
        )
