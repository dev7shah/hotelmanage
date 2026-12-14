from hmac import compare_digest
from typing import Annotated

from fastapi import Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import LOCAL_FRONTEND_ORIGINS, LOCAL_HOSTS, Settings, get_settings
from app.errors import AppError

bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
Configuration = Annotated[Settings, Depends(get_settings)]


def _require_key(credentials: HTTPAuthorizationCredentials | None, key: str, detail: str) -> None:
    if (
        len(key) < 32
        or credentials is None
        or not compare_digest(credentials.credentials.encode(), key.encode())
    ):
        raise AppError(401, "ACCESS_REQUIRED", detail)


def require_reviewer(credentials: Credentials, settings: Configuration, response: Response) -> None:
    _require_key(
        credentials, settings.reviewer_key.get_secret_value(), "Open the shared reviewer link."
    )
    response.headers["Cache-Control"] = "no-store"


def require_local_reviewer(
    request: Request, credentials: Credentials, settings: Configuration, response: Response
) -> None:
    if (
        request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and request.url.hostname in LOCAL_HOSTS
        and request.headers.get("origin") in (None, *LOCAL_FRONTEND_ORIGINS)
    ):
        response.headers["Cache-Control"] = "no-store"
        return
    require_reviewer(credentials, settings, response)


def require_booking_sender(
    credentials: Credentials, settings: Configuration, response: Response
) -> None:
    key = settings.booking_event_key.get_secret_value()
    if key and compare_digest(key.encode(), settings.reviewer_key.get_secret_value().encode()):
        raise AppError(503, "BOOKING_KEY_REQUIRED", "Configure a separate booking key.")
    _require_key(credentials, key, "A booking event key is required.")
    response.headers["Cache-Control"] = "no-store"
