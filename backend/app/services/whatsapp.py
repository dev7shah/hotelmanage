"""Official Cloud API boundary. No messages are sent without explicit configuration."""

import hmac
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.extractor import ExtractorProtocol
from app.config import Settings
from app.errors import AppError
from app.models import Room, RoomStatus, WhatsAppReply
from app.rate_limit import RequestRateLimiter
from app.services.guest_portal import (
    ACTION_LABELS,
    AMENITIES,
    CustomRequestIn,
    GuestSession,
    QuickRequestIn,
    read_guest_portal,
    submit_custom_request,
    submit_quick_request,
)


class Message(BaseModel):
    id: Annotated[str, Field(min_length=1, max_length=128)]
    sender: Annotated[str, Field(alias="from", pattern=r"^\d{5,15}$")]
    timestamp: int
    type: str
    text: dict[str, str] | None = None
    interactive: dict | None = None


class MessageBatch(BaseModel):
    metadata: dict[str, str] = Field(default_factory=dict)
    messages: list[Message] = Field(default_factory=list)


class Change(BaseModel):
    field: str
    value: MessageBatch


class Entry(BaseModel):
    changes: list[Change]


class Webhook(BaseModel):
    object: str
    entry: list[Entry]


class WhatsAppTransport(Protocol):
    def send(self, recipient: str, content: dict) -> None: ...


class CloudTransport:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, recipient: str, content: dict) -> None:
        settings = self.settings
        try:
            response = httpx.post(
                f"https://graph.facebook.com/{settings.whatsapp_graph_version}/"
                f"{settings.whatsapp_phone_number_id}/messages",
                headers={
                    "Authorization": f"Bearer {settings.whatsapp_access_token.get_secret_value()}"
                },
                json={"messaging_product": "whatsapp", "to": recipient, **content},
                timeout=8.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise AppError(
                502, "WHATSAPP_DELIVERY_FAILED", "Cloud API delivery could not be confirmed."
            ) from exc


def require_whatsapp(settings: Settings) -> None:
    if not settings.whatsapp_enabled:
        raise AppError(404, "WHATSAPP_DISABLED", "WhatsApp is disabled.")
    if not (
        settings.whatsapp_app_secret.get_secret_value()
        and settings.whatsapp_verify_token.get_secret_value()
        and settings.whatsapp_access_token.get_secret_value()
        and re.fullmatch(r"\d+", settings.whatsapp_phone_number_id)
        and re.fullmatch(r"v\d+\.\d+", settings.whatsapp_graph_version)
    ):
        raise AppError(503, "WHATSAPP_UNAVAILABLE", "WhatsApp requires Cloud API configuration.")


def verify_webhook(raw: bytes, signature: str, settings: Settings) -> list[Message]:
    require_whatsapp(settings)
    key = settings.whatsapp_app_secret.get_secret_value().encode()
    expected = b"sha256=" + hmac.digest(key, raw, "sha256").hex().encode()
    if not hmac.compare_digest(expected, signature.encode()):
        raise AppError(403, "INVALID_SIGNATURE", "Invalid webhook signature.")
    try:
        webhook = Webhook.model_validate_json(raw)
    except ValidationError as exc:
        raise AppError(400, "INVALID_WEBHOOK", "Invalid webhook payload.") from exc
    if webhook.object != "whatsapp_business_account":
        return []
    return [
        message
        for entry in webhook.entry
        for change in entry.changes
        if change.field == "messages"
        and change.value.metadata.get("phone_number_id") == settings.whatsapp_phone_number_id
        for message in change.value.messages
    ]


def _text(body: str) -> dict:
    return {"type": "text", "text": {"body": body}}


def _welcome() -> dict:
    rows = [{"id": f"service:{code}", "title": name} for code, name in ACTION_LABELS.items()]
    rows.append({"id": "status", "title": "Request status"})
    return {
        "type": "interactive",
        "interactive": {
            "type": "list",
            "body": {"text": "Welcome to Butler room service. Choose an option or type a request."},
            "action": {"button": "View services", "sections": [{"rows": rows}]},
        },
    }


def _selection(message: Message) -> str:
    if message.type != "interactive" or message.interactive is None:
        return ""
    reply = message.interactive.get("list_reply")
    if isinstance(reply, dict) and isinstance(reply.get("id"), str):
        return reply["id"]
    return ""


def _current_stay(
    db: Session, message: Message, settings: Settings, sent: datetime
) -> GuestSession | None:
    binding = settings.whatsapp_stay_bindings.get(message.sender)
    if binding is None or sent < binding.verified_at:
        return None
    with db.begin():
        room = db.scalars(
            select(Room).where(
                Room.current_stay_id == binding.stay_id, Room.status == RoomStatus.OCCUPIED
            )
        ).one_or_none()
        if room is None:
            return None
        return GuestSession(
            room_id=room.id,
            stay_id=binding.stay_id,
            expires_at=message.timestamp + 86_400,
        )


def _send_once(db: Session, message: Message, content: dict, transport: WhatsAppTransport) -> None:
    try:
        with db.begin():
            if db.get(WhatsAppReply, message.id) is not None:
                return
            db.add(WhatsAppReply(message_id=message.id))
            db.flush()
    except IntegrityError:
        with db.begin():
            if db.get(WhatsAppReply, message.id) is not None:
                return
        raise

    try:
        transport.send(message.sender, content)
    except AppError:
        # Allow a verified provider retry after a confirmed or uncertain transport failure.
        with db.begin():
            reply = db.get(WhatsAppReply, message.id)
            if reply is not None:
                db.delete(reply)
        raise


def handle_message(
    db: Session,
    message: Message,
    settings: Settings,
    rate_limiter: RequestRateLimiter,
    extractor: ExtractorProtocol,
    transport: WhatsAppTransport,
) -> None:
    try:
        sent = datetime.fromtimestamp(message.timestamp, UTC)
    except (ValueError, OSError, OverflowError):
        return
    now = datetime.now(UTC)
    if not now - timedelta(hours=24) < sent <= now + timedelta(minutes=1):
        return
    with db.begin():
        if db.get(WhatsAppReply, message.id) is not None:
            return
    if not rate_limiter.check_ip_rate_limit(f"whatsapp:{message.sender}"):
        return

    session = _current_stay(db, message, settings, sent)
    text = (message.text or {}).get("body", "").strip() if message.type == "text" else ""
    selection = _selection(message)
    if session is None:
        content = _text("Please contact the front desk to verify your number for room service.")
    elif selection == "status" or text.casefold() == "status":
        portal = read_guest_portal(db, session, settings)
        labels = {
            "waiting": "received",
            "queued": "queued for housekeeping",
            "in_progress": "partly fulfilled",
            "completed": "completed",
            "preference_saved": "preference saved",
            "closed": "closed",
        }
        updates = [
            f"Request #{request.id}: {labels[request.fulfillment]}"
            for request in portal.requests[:5]
        ]
        content = _text(
            "\n".join(updates) if updates else "You have no recent room-service requests."
        )
    elif selection.startswith("service:") and (action := selection[8:]) in ACTION_LABELS:
        quick = QuickRequestIn.model_validate(
            {
                "kind": "quick",
                "action": action,
                "request_id": message.id,
                "quantity": 1 if action in AMENITIES else None,
            }
        )
        receipt, _ = submit_quick_request(
            db, session, quick, settings, rate_limiter, channel="whatsapp"
        )
        content = _text(f"Request #{receipt.id} received. Reply STATUS for updates.")
    elif text and text.casefold() not in {"hi", "hello", "menu", "hey"}:
        if len(text) > 1000:
            content = _text("Please shorten your request to 1000 characters and send it again.")
        else:
            custom = CustomRequestIn(kind="message", message=text, request_id=message.id)
            receipt, _ = submit_custom_request(
                db, session, custom, settings, rate_limiter, extractor, channel="whatsapp"
            )
            content = _text(f"Request #{receipt.id} received. Reply STATUS for updates.")
    else:
        content = _welcome()

    if sent + timedelta(hours=24) > datetime.now(UTC):
        _send_once(db, message, content, transport)
