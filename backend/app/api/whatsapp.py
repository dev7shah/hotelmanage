import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import PlainTextResponse

from app.ai.extractor import ExtractorProtocol
from app.api.deps import get_extractor
from app.api.guest_portal import Configuration, Database, Limiter
from app.errors import AppError
from app.services.whatsapp import (
    CloudTransport,
    Message,
    handle_message,
    require_whatsapp,
    verify_webhook,
)

router = APIRouter(prefix="/api/v1/whatsapp/webhook", tags=["optional WhatsApp"])


@router.get("", response_class=PlainTextResponse)
def verify_subscription(
    settings: Configuration,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> str:
    require_whatsapp(settings)
    expected = settings.whatsapp_verify_token.get_secret_value().encode()
    if mode != "subscribe" or not challenge.isascii() or not challenge.isdigit():
        raise AppError(403, "INVALID_VERIFICATION", "Invalid webhook verification.")
    if not hmac.compare_digest(token.encode(), expected):
        raise AppError(403, "INVALID_VERIFICATION", "Invalid webhook verification.")
    return challenge


async def verified_messages(
    request: Request,
    settings: Configuration,
    signature: Annotated[str, Header(alias="X-Hub-Signature-256")] = "",
) -> list[Message]:
    require_whatsapp(settings)
    return verify_webhook(await request.body(), signature, settings)


@router.post("")
def receive_webhook(
    messages: Annotated[list[Message], Depends(verified_messages)],
    db: Database,
    rate_limiter: Limiter,
    settings: Configuration,
    extractor: Annotated[ExtractorProtocol, Depends(get_extractor)],
) -> dict:
    transport = CloudTransport(settings)
    for message in messages:
        try:
            handle_message(db, message, settings, rate_limiter, extractor, transport)
        except AppError as exc:
            # A departed stay or a throttled sender does not become valid on webhook retry.
            if exc.status_code in (401, 404, 409, 429):
                continue
            raise
    return {"status": "received"}
