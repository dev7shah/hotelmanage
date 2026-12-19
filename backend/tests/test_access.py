import asyncio

import httpx
import pytest
from fastapi import Response
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.api.access import require_booking_sender, require_reviewer
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import AppError
from app.main import create_app
from app.rate_limit import MAX_ACTIVE_CLIENTS, RequestRateLimiter
from tests.conftest import BOOKING_KEY, REVIEWER_KEY


def test_staff_and_booking_credentials_are_separate() -> None:
    settings = Settings(reviewer_key=REVIEWER_KEY, booking_event_key=BOOKING_KEY)

    reviewer = HTTPAuthorizationCredentials(scheme="Bearer", credentials=REVIEWER_KEY)
    sender = HTTPAuthorizationCredentials(scheme="Bearer", credentials=BOOKING_KEY)
    reviewer_response, booking_response = Response(), Response()
    require_reviewer(reviewer, settings, reviewer_response)
    require_booking_sender(sender, settings, booking_response)
    assert reviewer_response.headers["cache-control"] == "no-store"
    assert booking_response.headers["cache-control"] == "no-store"
    with pytest.raises(AppError):
        require_reviewer(sender, settings, Response())
    with pytest.raises(AppError):
        require_booking_sender(reviewer, settings, Response())


def test_review_routes_require_a_link_and_reset_has_its_own_switch() -> None:
    settings = Settings(reviewer_key=SecretStr(REVIEWER_KEY), demo_reset_enabled=False)
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: settings

    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        ) as client:
            for path in ("/api/v1/rooms", "/api/v1/cleaners", "/api/v1/guest-requests"):
                assert (await client.get(path)).status_code == 401
            headers = {"Authorization": f"Bearer {REVIEWER_KEY}"}
            response = await client.post(
                "/api/v1/demo/reset", json={"confirm": True}, headers=headers
            )
            assert response.status_code == 404
            assert response.json()["code"] == "DEMO_RESET_DISABLED"

    asyncio.run(check())


def test_keyless_development_requires_loopback_and_a_local_origin(db_session: Session) -> None:
    app = create_app(local_development=True)
    app.dependency_overrides[get_settings] = lambda: Settings(reviewer_key="", booking_event_key="")
    app.dependency_overrides[get_db] = lambda: db_session
    url = "http://127.0.0.1:8000"
    path = "/api/v1/rooms"
    local = TestClient(app, base_url=url, client=("127.0.0.1", 12345))
    response = local.get(path, headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert len(response.json()) == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["cache-control"] == "no-store"
    assert local.get(path, headers={"Origin": "https://public.example"}).status_code == 401
    assert local.get(path, headers={"Host": "public.example"}).status_code == 401
    remote = TestClient(app, base_url=url, client=("192.0.2.1", 12345))
    assert remote.get(path).status_code == 401
    assert local.post("/api/v1/booking-events", json={}).status_code == 401


def test_hosted_app_requires_reviewer_key_even_on_loopback() -> None:
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 12345))
    assert client.get("/api/v1/rooms").status_code == 401


def test_request_body_limit_returns_413(client: TestClient) -> None:
    response = client.post("/api/v1/demo/reset", json={"confirm": True, "padding": "x" * 65536})
    assert response.status_code == 413


def test_rate_limiter_expires_idle_clients_and_caps_active_clients() -> None:
    limiter = RequestRateLimiter(per_minute_limit=2, daily_ai_limit=1)
    for client in range(MAX_ACTIVE_CLIENTS):
        assert limiter.check_ip_rate_limit(str(client), now_ts=0)
    assert not limiter.check_ip_rate_limit("new", now_ts=59)
    assert limiter.check_ip_rate_limit("0", now_ts=59)
    assert not limiter.check_ip_rate_limit("0", now_ts=59)
    assert limiter.check_ip_rate_limit("new", now_ts=60)


def test_inbox_pagination_and_guest_room_projection(client: TestClient) -> None:
    first = client.get("/api/v1/guest-requests", params={"limit": 1})
    second = client.get("/api/v1/guest-requests", params={"limit": 1, "offset": 1})
    assert first.status_code == second.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    assert len(first.json()) == len(second.json()) == 1
    assert first.json()[0]["id"] != second.json()[0]["id"]
    assert client.get("/api/v1/guest-requests", params={"limit": 51}).status_code == 422

    room = client.get("/api/v1/guest-requests/demo-room")
    assert room.status_code == 200
    assert room.json()["number"] == "101"
    assert set(room.json()) == {"room_id", "number", "stay_id"}
