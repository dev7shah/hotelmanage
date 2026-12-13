from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CleanerOut
from app.services import rooms as room_service

router = APIRouter(prefix="/api/v1/cleaners", tags=["cleaners"])


@router.get("", response_model=list[CleanerOut])
def get_cleaners(db: Annotated[Session, Depends(get_db)]) -> list[CleanerOut]:
    return room_service.list_cleaners(db)
