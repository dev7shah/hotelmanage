import ipaddress
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.ai.extractor import ExtractorProtocol
from app.api.deps import get_extractor, get_rate_limiter
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import AppError
from app.rate_limit import RequestRateLimiter
from app.schemas import GuestRequestCreateIn, GuestRequestOut, GuestRequestResolveIn
from app.services import requests as request_service

router = APIRouter(prefix="/api/v1/guest-requests", tags=["guest-requests"])


def _parse_ip(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(raw.strip())
    except ValueError:
        return None


def _is_trusted_proxy(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    settings: Settings,
) -> bool:
    return any(ip_obj in net for net in settings.trusted_proxy_networks)


def _client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP without trusting unverified client-supplied forwarding headers."""
    peer_host = request.client.host if request.client else "unknown"
    if not settings.trust_proxy_headers:
        return peer_host

    peer_ip = _parse_ip(peer_host)
    if peer_ip is None or not _is_trusted_proxy(peer_ip, settings):
        return peer_host

    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return peer_host

    # Walk right-to-left so spoofed leftmost values added by a client cannot bypass limits.
    for entry in reversed(forwarded.split(",")):
        parsed = _parse_ip(entry)
        if parsed is None:
            return peer_host
        if not _is_trusted_proxy(parsed, settings):
            return str(parsed)

    return peer_host


@router.post("", response_model=GuestRequestOut, status_code=status.HTTP_201_CREATED)
def submit_guest_request(
    payload: GuestRequestCreateIn,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    extractor: Annotated[ExtractorProtocol, Depends(get_extractor)],
    rate_limiter: Annotated[RequestRateLimiter, Depends(get_rate_limiter)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GuestRequestOut:
    if not settings.legacy_web_requests_enabled:
        raise AppError(404, "WEB_REQUESTS_DISABLED", "Use the room guest portal to send a request.")
    result, created = request_service.submit_guest_request(
        db=db,
        payload=payload,
        extractor=extractor,
        rate_limiter=rate_limiter,
        settings=settings,
        client_ip=_client_ip(request, settings),
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return result


@router.get("", response_model=list[GuestRequestOut])
def list_guest_requests(
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> list[GuestRequestOut]:
    return request_service.list_guest_requests(db, status_filter=status_filter)


@router.get("/{request_id}", response_model=GuestRequestOut)
def get_guest_request(
    request_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> GuestRequestOut:
    return request_service.get_guest_request(db, request_id=request_id)


@router.post("/{request_id}/resolve", response_model=GuestRequestOut)
def resolve_guest_request(
    request_id: int,
    payload: GuestRequestResolveIn,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GuestRequestOut:
    return request_service.resolve_guest_request(
        db=db,
        request_id=request_id,
        payload=payload,
        settings=settings,
    )
