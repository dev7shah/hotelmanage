import base64
import binascii
import hmac
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.extractor import ExtractorProtocol
from app.config import Settings
from app.errors import AppError
from app.models import GuestRequest, GuestRequestStatus, Room, RoomStatus, TaskType
from app.rate_limit import RequestRateLimiter
from app.schemas import GuestRequestCreateIn, GuestRequestOut, ResolveNoteIn, ResolveTaskIn
from app.services.requests import (
    RequestChannel,
    _hydrate_requests,
    add_request_items,
    find_request_replay,
    submit_guest_request,
)

QuickAction = Literal["towels", "pillows", "blankets", "toiletries", "clean_room", "skip_cleaning"]
AMENITIES = {
    "towels": "Fresh towels",
    "pillows": "Extra pillows",
    "blankets": "Extra blankets",
    "toiletries": "Toiletries",
}
ACTION_LABELS = {
    **AMENITIES,
    "clean_room": "Request room cleaning",
    "skip_cleaning": "Skip cleaning today",
}
RequestId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class QuickRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["quick"]
    action: QuickAction
    quantity: int | None = Field(default=None, ge=1, le=5, strict=True)
    request_id: RequestId

    @model_validator(mode="after")
    def validate_quantity(self) -> "QuickRequestIn":
        if (self.action in AMENITIES) != (self.quantity is not None):
            raise ValueError("Quantity is required for amenities only.")
        return self


class CustomRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["message"]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    request_id: RequestId


class GuestSession(BaseModel):
    room_id: int
    stay_id: str
    expires_at: int
    demo: bool = False


class GuestReceipt(BaseModel):
    id: int
    message: str
    created_at: datetime
    processing: Literal["received", "reviewing", "recorded"]
    fulfillment: Literal[
        "waiting", "queued", "in_progress", "completed", "preference_saved", "closed"
    ]


class GuestPortalOut(BaseModel):
    room_number: str
    demo: bool
    hotel_timezone: str
    server_time: datetime
    requests: list[GuestReceipt]


def _session_key(settings: Settings) -> bytes:
    if len(settings.guest_session_secret) < 32:
        raise AppError(503, "GUEST_PORTAL_UNAVAILABLE", "Room service is unavailable right now.")
    return settings.guest_session_secret.encode()


def issue_guest_token(room: Room, settings: Settings, *, demo: bool = False) -> str:
    if room.status != RoomStatus.OCCUPIED or room.current_stay_id is None:
        raise AppError(409, "STAY_ENDED", "This room does not have an active guest stay.")
    session = GuestSession(
        room_id=room.id,
        stay_id=room.current_stay_id,
        expires_at=int((datetime.now(UTC) + timedelta(days=7)).timestamp()),
        demo=demo,
    )
    encoded = base64.urlsafe_b64encode(session.model_dump_json().encode())
    signature = hmac.digest(_session_key(settings), b"butler-guest-v1:" + encoded, "sha256")
    return f"{encoded.decode()}.{signature.hex()}"


def verify_guest_token(token: str, settings: Settings) -> GuestSession:
    key = _session_key(settings)
    try:
        if len(token) > 512:
            raise ValueError("Overlong token")
        encoded, signature = token.split(".")
        expected = hmac.digest(key, b"butler-guest-v1:" + encoded.encode(), "sha256")
        if not hmac.compare_digest(expected, bytes.fromhex(signature)):
            raise ValueError("Invalid signature")
        session = GuestSession.model_validate_json(base64.urlsafe_b64decode(encoded))
        if session.expires_at <= datetime.now(UTC).timestamp():
            raise ValueError("Expired session")
        if session.demo and not settings.guest_demo_enabled:
            raise ValueError("Demo is disabled")
    except (ValueError, ValidationError, binascii.Error) as exc:
        raise AppError(
            401, "INVALID_GUEST_SESSION", "This room link has expired or is invalid."
        ) from exc
    return session


def active_guest_room(db: Session, session: GuestSession, *, write: bool = False) -> Room:
    room = db.scalar(
        select(Room)
        .where(Room.id == session.room_id)
        .execution_options(populate_existing=True)
        .with_for_update(read=not write)
    )
    if (
        room is None
        or room.status != RoomStatus.OCCUPIED
        or room.current_stay_id != session.stay_id
    ):
        raise AppError(401, "STAY_ENDED", "This guest session has ended.")
    return room


def guest_receipt(request: GuestRequestOut) -> GuestReceipt:
    processing: Literal["received", "reviewing", "recorded"]
    fulfillment: Literal[
        "waiting", "queued", "in_progress", "completed", "preference_saved", "closed"
    ]
    if request.processing_state == "processing":
        processing = "received"
    elif request.processing_state in ("interrupted", "needs_review"):
        processing = "reviewing"
    else:
        processing = "recorded"

    task_states = {task.status for task in request.tasks}
    if "pending" in task_states:
        fulfillment = "in_progress" if "completed" in task_states else "queued"
    elif task_states == {"completed"}:
        fulfillment = "completed"
    elif task_states:
        fulfillment = "closed"
    elif request.notes:
        fulfillment = "preference_saved"
    else:
        fulfillment = "closed" if processing == "recorded" else "waiting"

    return GuestReceipt(
        id=request.id,
        message=request.original_message,
        created_at=request.created_at,
        processing=processing,
        fulfillment=fulfillment,
    )


def read_guest_portal(db: Session, session: GuestSession, settings: Settings) -> GuestPortalOut:
    with db.begin():
        room = active_guest_room(db, session)
        requests = db.scalars(
            select(GuestRequest)
            .where(
                GuestRequest.room_id == room.id,
                GuestRequest.stay_id == session.stay_id,
                GuestRequest.channel.in_(("in_room", "web", "whatsapp")),
            )
            .order_by(GuestRequest.created_at.desc(), GuestRequest.id.desc())
            .limit(20)
        ).all()
        return GuestPortalOut(
            room_number=room.number,
            demo=session.demo,
            hotel_timezone=settings.hotel_timezone,
            server_time=datetime.now(UTC),
            requests=[guest_receipt(req) for req in _hydrate_requests(db, list(requests))],
        )


def submit_quick_request(
    db: Session,
    session: GuestSession,
    action: QuickRequestIn,
    settings: Settings,
    rate_limiter: RequestRateLimiter,
    *,
    channel: RequestChannel,
) -> tuple[GuestReceipt, bool]:
    label = ACTION_LABELS[action.action]
    message = f"{label} × {action.quantity}" if action.quantity is not None else label
    payload = GuestRequestCreateIn(
        room_id=session.room_id,
        stay_id=session.stay_id,
        message=message,
        external_message_id=action.request_id,
    )
    try:
        with db.begin():
            active_guest_room(db, session, write=True)
            existing = find_request_replay(db, payload, channel, action.action)
            if existing is not None:
                return guest_receipt(existing), False
            if not rate_limiter.check_ip_rate_limit(f"stay:{session.stay_id}"):
                raise AppError(
                    429, "RATE_LIMIT_EXCEEDED", "Too many requests. Please try again in a minute."
                )
            now = datetime.now(UTC)
            req = GuestRequest(
                room_id=session.room_id,
                stay_id=session.stay_id,
                channel=channel,
                action_code=action.action,
                external_message_id=action.request_id,
                original_message=message,
                status=GuestRequestStatus.PROCESSED,
                created_at=now,
                processed_at=now,
            )
            db.add(req)
            db.flush()
            tasks = []
            notes = []
            if action.action == "skip_cleaning":
                notes.append(ResolveNoteIn(type="skip_cleaning", content=label, duration="today"))
            elif action.action == "clean_room":
                tasks.append(ResolveTaskIn(type=TaskType.STAYOVER_CLEANING, description=label))
            else:
                tasks.append(
                    ResolveTaskIn(
                        type=TaskType.AMENITY_DELIVERY, description=label, quantity=action.quantity
                    )
                )
            add_request_items(db, req, tasks, notes, now, settings)
            db.flush()
            return guest_receipt(_hydrate_requests(db, [req])[0]), True
    except IntegrityError:
        with db.begin():
            active_guest_room(db, session)
            existing = find_request_replay(db, payload, channel, action.action)
            if existing is not None:
                return guest_receipt(existing), False
        raise


def submit_custom_request(
    db: Session,
    session: GuestSession,
    message: CustomRequestIn,
    settings: Settings,
    rate_limiter: RequestRateLimiter,
    extractor: ExtractorProtocol,
    *,
    channel: RequestChannel,
) -> tuple[GuestReceipt, bool]:
    with db.begin():
        active_guest_room(db, session)
    result, created = submit_guest_request(
        db,
        GuestRequestCreateIn(
            room_id=session.room_id,
            stay_id=session.stay_id,
            message=message.message,
            external_message_id=message.request_id,
        ),
        extractor,
        rate_limiter,
        settings,
        client_ip=f"stay:{session.stay_id}",
        channel=channel,
    )
    return guest_receipt(result), created
