from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.errors import NotFoundError
from app.schemas import DemoResetIn, DemoResetOut
from app.services import demo as demo_service

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])


@router.post("/reset", response_model=DemoResetOut)
def reset_demo(
    _payload: DemoResetIn,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DemoResetOut:
    if not settings.demo_reset_enabled:
        raise NotFoundError("DEMO_RESET_DISABLED", "Demo reset is disabled.")
    return demo_service.reset_demo_data(db)
