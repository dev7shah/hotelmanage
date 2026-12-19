from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
    ExtractorProtocol,
    validate_and_normalize_extraction,
)
from app.config import Settings
from app.errors import AppError, ConflictError, NotFoundError
from app.models import (
    GuestNote,
    GuestRequest,
    GuestRequestStatus,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
)
from app.rate_limit import RequestRateLimiter
from app.schemas import (
    GuestNoteOut,
    GuestRequestCreateIn,
    GuestRequestOut,
    GuestRequestResolveIn,
    ProcessingState,
    ResolveNoteIn,
    ResolveTaskIn,
)
from app.seed import hotel_day_end_utc
from app.services.rooms import task_to_schema

INTERRUPTED_THRESHOLD = timedelta(seconds=30)


def _resolve_valid_until(
    duration: Literal["today", "stay"] | None,
    created_at: datetime,
    tz_name: str,
) -> datetime | None:
    if duration == "today":
        return hotel_day_end_utc(created_at, tz_name)
    return None


def add_request_items(
    db: Session,
    req: GuestRequest,
    tasks: list[ResolveTaskIn],
    notes: list[ResolveNoteIn],
    now: datetime,
    settings: Settings,
) -> None:
    for task in tasks:
        db.add(
            Task(
                room_id=req.room_id,
                stay_id=req.stay_id,
                source_request_id=req.id,
                type=task.type,
                description=task.description,
                quantity=task.quantity,
                status=TaskStatus.PENDING,
                created_at=now,
            )
        )
    for note in notes:
        db.add(
            GuestNote(
                room_id=req.room_id,
                stay_id=req.stay_id,
                source_request_id=req.id,
                type=note.type,
                content=note.content,
                valid_until=_resolve_valid_until(
                    note.duration, req.created_at, settings.hotel_timezone
                ),
                created_at=now,
            )
        )


def _compute_processing_state(req: GuestRequest, now_utc: datetime) -> ProcessingState:
    if req.status == GuestRequestStatus.RECEIVED:
        if now_utc - req.created_at < INTERRUPTED_THRESHOLD:
            return "processing"
        return "interrupted"
    if req.status == GuestRequestStatus.NEEDS_REVIEW:
        return "needs_review"
    if req.status == GuestRequestStatus.PROCESSED:
        return "processed"
    return "resolved"


def _hydrate_requests(db: Session, requests: list[GuestRequest]) -> list[GuestRequestOut]:
    if not requests:
        return []

    now_utc = datetime.now(UTC)
    req_ids = [r.id for r in requests]
    room_ids = list({r.room_id for r in requests})

    rooms = db.scalars(select(Room).where(Room.id.in_(room_ids))).all()
    room_by_id = {r.id: r for r in rooms}

    tasks = db.scalars(
        select(Task)
        .options(selectinload(Task.assigned_cleaner))
        .where(Task.source_request_id.in_(req_ids))
        .order_by(Task.created_at.asc(), Task.id.asc())
    ).all()
    tasks_by_req: dict[int, list[Task]] = {rid: [] for rid in req_ids}
    for task in tasks:
        if task.source_request_id is not None:
            tasks_by_req[task.source_request_id].append(task)

    notes = db.scalars(
        select(GuestNote)
        .where(GuestNote.source_request_id.in_(req_ids))
        .order_by(GuestNote.created_at.asc(), GuestNote.id.asc())
    ).all()
    notes_by_req: dict[int, list[GuestNote]] = {rid: [] for rid in req_ids}
    for note in notes:
        if note.source_request_id is not None:
            notes_by_req[note.source_request_id].append(note)

    results: list[GuestRequestOut] = []
    for req in requests:
        room = room_by_id[req.room_id]
        is_current_stay = room.status == RoomStatus.OCCUPIED and room.current_stay_id == req.stay_id
        results.append(
            GuestRequestOut(
                id=req.id,
                room_id=req.room_id,
                room_number=room.number,
                room_floor=room.floor,
                room_type=room.room_type,
                stay_id=req.stay_id,
                is_current_stay=is_current_stay,
                processing_state=_compute_processing_state(req, now_utc),
                channel=req.channel,
                external_message_id=req.external_message_id,
                original_message=req.original_message,
                status=GuestRequestStatus(req.status),
                review_reason=req.review_reason,
                extracted_payload=req.extracted_payload,
                failure_reason=req.failure_reason,
                resolution_note=req.resolution_note,
                created_at=req.created_at,
                processed_at=req.processed_at,
                reviewed_at=req.reviewed_at,
                tasks=[task_to_schema(t) for t in tasks_by_req[req.id]],
                notes=[GuestNoteOut.model_validate(note) for note in notes_by_req[req.id]],
            )
        )
    return results


def _find_request_replay(db: Session, payload: GuestRequestCreateIn) -> GuestRequestOut | None:
    if payload.external_message_id is None:
        return None
    existing = db.scalar(
        select(GuestRequest).where(
            GuestRequest.channel == "web",
            GuestRequest.external_message_id == payload.external_message_id,
        )
    )
    if existing is None:
        return None
    if (
        existing.room_id != payload.room_id
        or existing.original_message != payload.message
        or existing.stay_id != payload.stay_id
    ):
        raise ConflictError(
            "IDEMPOTENCY_CONFLICT",
            "This submission identifier was already used for a different stay or message.",
        )
    return _hydrate_requests(db, [existing])[0]


def submit_guest_request(
    db: Session,
    payload: GuestRequestCreateIn,
    extractor: ExtractorProtocol,
    rate_limiter: RequestRateLimiter,
    settings: Settings,
    client_ip: str,
) -> tuple[GuestRequestOut, bool]:
    """Two-transaction persist-first guest request extraction pipeline.

    Returns (GuestRequestOut, created) where created=False indicates an idempotent retry.
    """
    # Fast deduplication check before consuming rate-limit or AI quota
    with db.begin():
        existing_out = _find_request_replay(db, payload)
        if existing_out is not None:
            return existing_out, False

    if not rate_limiter.check_ip_rate_limit(client_ip):
        raise AppError(
            status_code=429,
            code="RATE_LIMIT_EXCEEDED",
            detail="Too many guest requests from this address. Please wait a minute and try again.",
        )

    # TX1: Validate occupied room & stay, persist raw message, and commit before calling LLM
    try:
        with db.begin():
            existing_out = _find_request_replay(db, payload)
            if existing_out is not None:
                return existing_out, False

            room = db.scalar(select(Room).where(Room.id == payload.room_id).with_for_update())
            if room is None:
                raise NotFoundError("ROOM_NOT_FOUND", f"Room {payload.room_id} not found")

            if room.status != RoomStatus.OCCUPIED or room.current_stay_id is None:
                raise ConflictError(
                    "ROOM_NOT_OCCUPIED",
                    f"Room {room.number} is {room.status}; requests require an occupied room.",
                )
            if room.current_stay_id != payload.stay_id:
                raise ConflictError(
                    "STAY_CHANGED", "The guest stay changed. Select an occupied room again."
                )

            now_utc = datetime.now(UTC)
            guest_request = GuestRequest(
                room_id=room.id,
                stay_id=room.current_stay_id,
                external_message_id=payload.external_message_id,
                original_message=payload.message,
                status=GuestRequestStatus.RECEIVED,
                created_at=now_utc,
            )
            db.add(guest_request)
            db.flush()
            request_id = guest_request.id
            original_message = guest_request.original_message
    except IntegrityError:
        # Handle concurrent retry racing past initial lookup on uq_guest_req_channel_ext_id
        with db.begin():
            existing_out = _find_request_replay(db, payload)
            if existing_out is not None:
                return existing_out, False
        raise

    # External LLM call runs with ZERO open DB transactions or row locks
    validated_result: AIExtractionResult | None = None
    candidate_payload: dict | None = None
    failure_reason: str | None = None
    review_reason: str | None = None

    if not rate_limiter.try_consume_ai_call():
        failure_reason = "Daily AI extraction limit reached"
        review_reason = "Daily AI extraction quota reached; queued for manual staff review"
    else:
        try:
            raw_result = extractor.extract(original_message)
            validated_result = validate_and_normalize_extraction(original_message, raw_result)
            candidate_payload = validated_result.model_dump(mode="json")
            review_reason = validated_result.review_reason
        except ExtractionTimeoutError as exc:
            failure_reason = str(exc)
            review_reason = "AI extraction timed out — manual staff review required"
        except ExtractionProviderError as exc:
            failure_reason = str(exc)
            review_reason = "AI extraction service unavailable — manual staff review required"
        except ExtractionValidationError as exc:
            failure_reason = str(exc)
            candidate_payload = exc.candidate_payload
            review_reason = "AI output failed validation — manual staff review required"
        except Exception:
            failure_reason = "AI extraction failed unexpectedly"
            review_reason = "AI extraction failed — manual staff review required"

    # TX2: Expire TX1 identity map cache, then lock rooms -> guest_requests fresh from DB
    db.expire_all()
    with db.begin():
        room = db.scalar(
            select(Room)
            .where(Room.id == payload.room_id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        req = db.scalar(
            select(GuestRequest)
            .where(GuestRequest.id == request_id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        if room is None or req is None:
            raise ConflictError(
                "DEMO_RESET_CONFLICT",
                "Demo data was reset while this request was being processed.",
            )

        # Never allow a late AI response to overwrite an already resolved/processed request
        if req.status != GuestRequestStatus.RECEIVED:
            return _hydrate_requests(db, [req])[0], True

        processed_at = datetime.now(UTC)
        req.processed_at = processed_at
        req.extracted_payload = candidate_payload
        req.failure_reason = failure_reason

        if room.status != RoomStatus.OCCUPIED or room.current_stay_id != req.stay_id:
            req.status = GuestRequestStatus.NEEDS_REVIEW
            req.review_reason = "Guest checked out while request was being processed"
        elif validated_result is None or validated_result.needs_review:
            req.status = GuestRequestStatus.NEEDS_REVIEW
            req.review_reason = review_reason or "Flagged for human review"
        else:
            req.status = GuestRequestStatus.PROCESSED
            req.review_reason = None
            req.failure_reason = None

            for task_item in validated_result.tasks:
                db.add(
                    Task(
                        room_id=room.id,
                        stay_id=req.stay_id,
                        source_request_id=req.id,
                        type=task_item.type,
                        description=task_item.description.strip(),
                        quantity=task_item.quantity,
                        status=TaskStatus.PENDING,
                        created_at=processed_at,
                    )
                )
            for note_item in validated_result.notes:
                db.add(
                    GuestNote(
                        room_id=room.id,
                        stay_id=req.stay_id,
                        source_request_id=req.id,
                        type=note_item.type,
                        content=note_item.content.strip(),
                        valid_until=_resolve_valid_until(
                            note_item.duration, req.created_at, settings.hotel_timezone
                        ),
                        created_at=processed_at,
                    )
                )

        db.flush()
        return _hydrate_requests(db, [req])[0], True


def list_guest_requests_page(
    db: Session,
    status_filter: str | None = None,
    *,
    floor: int | None = None,
    room_id: int | None = None,
    search: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[GuestRequestOut], int]:
    with db.begin():
        now_utc = datetime.now(UTC)
        query = select(GuestRequest).join(Room, GuestRequest.room_id == Room.id)

        if status_filter == "attention":
            cutoff = now_utc - INTERRUPTED_THRESHOLD
            query = query.where(
                or_(
                    GuestRequest.status == GuestRequestStatus.NEEDS_REVIEW,
                    and_(
                        GuestRequest.status == GuestRequestStatus.RECEIVED,
                        GuestRequest.created_at <= cutoff,
                    ),
                )
            )
        elif status_filter is not None:
            try:
                enum_status = GuestRequestStatus(status_filter)
            except ValueError as exc:
                raise AppError(
                    status_code=422,
                    code="INVALID_STATUS_FILTER",
                    detail=f"Invalid request status filter: {status_filter}",
                ) from exc
            query = query.where(GuestRequest.status == enum_status)

        if floor is not None:
            query = query.where(Room.floor == floor)
        if room_id is not None:
            query = query.where(GuestRequest.room_id == room_id)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.where(
                or_(
                    Room.number.ilike(term),
                    GuestRequest.original_message.ilike(term),
                    GuestRequest.review_reason.ilike(term),
                )
            )

        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
        ordered = query.order_by(GuestRequest.created_at.desc(), GuestRequest.id.desc())
        reqs = db.scalars(ordered.limit(limit).offset(offset)).all()
        return _hydrate_requests(db, list(reqs)), total


def list_guest_requests(
    db: Session,
    status_filter: str | None = None,
    *,
    limit: int = 25,
    offset: int = 0,
) -> list[GuestRequestOut]:
    items, _total = list_guest_requests_page(
        db, status_filter=status_filter, limit=limit, offset=offset
    )
    return items


def get_guest_request(db: Session, request_id: int) -> GuestRequestOut:
    with db.begin():
        req = db.get(GuestRequest, request_id)
        if req is None:
            raise NotFoundError("REQUEST_NOT_FOUND", f"Guest request {request_id} not found")
        return _hydrate_requests(db, [req])[0]


def resolve_guest_request(
    db: Session,
    request_id: int,
    payload: GuestRequestResolveIn,
    settings: Settings,
) -> GuestRequestOut:
    """Resolve a pending review or interrupted guest request atomically under row locks."""
    with db.begin():
        req_room_id = db.scalar(select(GuestRequest.room_id).where(GuestRequest.id == request_id))
        if req_room_id is None:
            raise NotFoundError("REQUEST_NOT_FOUND", f"Guest request {request_id} not found")

        # Global lock order: rooms -> guest_requests
        room = db.scalar(select(Room).where(Room.id == req_room_id).with_for_update())
        req = db.scalar(select(GuestRequest).where(GuestRequest.id == request_id).with_for_update())
        if room is None or req is None:
            raise NotFoundError("REQUEST_NOT_FOUND", f"Guest request {request_id} not found")

        if req.status not in (GuestRequestStatus.NEEDS_REVIEW, GuestRequestStatus.RECEIVED):
            raise ConflictError(
                "REQUEST_ALREADY_RESOLVED",
                f"Request {req.id} already has status '{req.status}' and cannot be resolved again.",
            )

        now_utc = datetime.now(UTC)

        if payload.action == "approve":
            if room.status != RoomStatus.OCCUPIED or room.current_stay_id != req.stay_id:
                raise ConflictError(
                    "STAY_NO_LONGER_ACTIVE",
                    (
                        f"Guest in Room {room.number} has already checked out. "
                        "Dismiss this request instead of creating tasks for a departed stay."
                    ),
                )

            add_request_items(db, req, payload.tasks, payload.notes, now_utc, settings)
            req.resolution_note = payload.resolution_note or "Approved and tasks created by staff"
        else:
            req.resolution_note = payload.resolution_note or "Dismissed by staff"

        req.status = GuestRequestStatus.RESOLVED
        req.reviewed_at = now_utc
        if req.processed_at is None:
            req.processed_at = now_utc

        db.flush()
        return _hydrate_requests(db, [req])[0]
