from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_extractor
from app.config import Settings, get_settings
from app.errors import AppError
from app.main import app
from app.models import Room, RoomStatus, TaskStatus
from app.services.guest_portal import (
    QuickRequestIn,
    guest_receipt,
    issue_guest_token,
    verify_guest_token,
)

GUEST = "/api/v1/guest"


@pytest.fixture
def portal_settings(client: TestClient, monkeypatch) -> Settings:
    settings = Settings(
        guest_session_secret="test-secret-" * 4,
        guest_demo_enabled=True,
        legacy_web_requests_enabled=False,
    )
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    return settings


def _auth(client: TestClient) -> dict[str, str]:
    response = client.post(f"{GUEST}/demo-session")
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_guest_token_is_signed_and_bound_to_stay() -> None:
    settings = Settings(guest_session_secret="test-secret-" * 4, guest_demo_enabled=True)
    room = Room(id=101, number="101", status=RoomStatus.OCCUPIED, current_stay_id="stay-test")
    token = issue_guest_token(room, settings, demo=True)
    assert verify_guest_token(token, settings).stay_id == "stay-test"
    with pytest.raises(AppError, match="expired or is invalid"):
        verify_guest_token(token[:-1] + ("0" if token[-1] != "0" else "1"), settings)
    settings.guest_demo_enabled = False
    with pytest.raises(AppError, match="expired or is invalid"):
        verify_guest_token(token, settings)


def test_receipt_completion_depends_on_tasks_not_processing() -> None:
    request = SimpleNamespace(
        id=1,
        original_message="Towels",
        created_at=datetime.now(UTC),
        processing_state="processed",
        notes=[],
        tasks=[SimpleNamespace(status=TaskStatus.PENDING)],
    )
    assert guest_receipt(request).fulfillment == "queued"
    request.tasks.append(SimpleNamespace(status=TaskStatus.COMPLETED))
    assert guest_receipt(request).fulfillment == "in_progress"
    request.tasks[0].status = TaskStatus.COMPLETED
    assert guest_receipt(request).fulfillment == "completed"
    request.tasks[0].status = TaskStatus.CANCELLED
    assert guest_receipt(request).fulfillment == "closed"
    request.tasks.clear()
    request.processing_state = "needs_review"
    receipt = guest_receipt(request)
    assert (receipt.processing, receipt.fulfillment) == ("reviewing", "waiting")


@pytest.mark.parametrize(
    ("action", "quantity"),
    [("towels", None), ("pillows", 6), ("blankets", True), ("skip_cleaning", 1)],
)
def test_invalid_quantity_is_rejected(action, quantity) -> None:
    with pytest.raises(ValueError):
        QuickRequestIn(kind="quick", action=action, quantity=quantity, request_id="test")


def test_portal_actions_share_staff_records_and_never_build_extractor(
    client: TestClient, portal_settings: Settings, monkeypatch
) -> None:
    def unavailable():
        raise AssertionError("Quick actions must not depend on the extractor.")

    monkeypatch.setitem(app.dependency_overrides, get_extractor, unavailable)
    headers = _auth(client)
    assert client.get(GUEST).status_code == 401
    portal = client.get(GUEST, headers=headers).json()
    assert portal["room_number"] == "101"
    assert set(portal) == {"room_number", "hotel_timezone", "server_time", "demo", "requests"}

    delivery = {"kind": "quick", "action": "towels", "quantity": 2, "request_id": "test-towels"}
    endpoint = f"{GUEST}/requests/quick"
    assert (
        client.post(endpoint, json={**delivery, "room_id": 104}, headers=headers).status_code == 422
    )
    response = client.post(endpoint, json=delivery, headers=headers)
    assert response.status_code == 201
    receipt = response.json()
    assert receipt["fulfillment"] == "queued"
    assert "tasks" not in receipt and "extracted_payload" not in receipt
    retry = client.post(endpoint, json=delivery, headers=headers)
    assert retry.status_code == 200 and retry.json()["id"] == receipt["id"]
    assert (
        client.post(endpoint, json={**delivery, "quantity": 3}, headers=headers).status_code == 409
    )
    staff = client.get(f"/api/v1/guest-requests/{receipt['id']}").json()
    assert staff["channel"] == "in_room" and staff["action_code"] == "towels"
    assert staff["extracted_payload"] is None and len(staff["tasks"]) == 1
    assert staff["tasks"][0]["quantity"] == 2
    assert client.post(f"/api/v1/tasks/{staff['tasks'][0]['id']}/complete").status_code == 200
    assert client.get(GUEST, headers=headers).json()["requests"][0]["fulfillment"] == "completed"

    for action in ("pillows", "blankets", "toiletries", "clean_room", "skip_cleaning"):
        quantity = 1 if action in ("pillows", "blankets", "toiletries") else None
        result = client.post(
            endpoint,
            json={"kind": "quick", "action": action, "quantity": quantity, "request_id": action},
            headers=headers,
        )
        assert result.status_code == 201, result.text
        request = client.get(f"/api/v1/guest-requests/{result.json()['id']}").json()
        if action == "skip_cleaning":
            assert request["notes"][0]["valid_until"] and not request["tasks"]
            assert result.json()["fulfillment"] == "preference_saved"
        elif action == "clean_room":
            assert request["tasks"][0]["type"] == "stayover_cleaning"
        else:
            assert request["tasks"][0]["type"] == "amenity_delivery"


def test_natural_request_fallback_and_checkout_isolation(
    client: TestClient, portal_settings: Settings, db_session: Session
) -> None:
    headers = _auth(client)
    assert (
        client.post(
            "/api/v1/guest-requests", json={"room_id": 1, "message": "Bypass the room link"}
        ).status_code
        == 404
    )
    response = client.post(
        f"{GUEST}/requests/message",
        json={
            "kind": "message",
            "message": "Could we please have something soft?",
            "request_id": "custom",
        },
        headers=headers,
    )
    assert response.status_code == 201
    receipt = response.json()
    assert receipt["processing"] == "reviewing" and receipt["fulfillment"] == "waiting"
    assert "review_reason" not in receipt and "failure_reason" not in receipt
    staff = client.get(f"/api/v1/guest-requests/{receipt['id']}").json()
    assert staff["original_message"] == receipt["message"] and not staff["tasks"]
    other = db_session.scalar(select(Room).where(Room.number == "104"))
    other_token = issue_guest_token(other, portal_settings)
    other_headers = {"Authorization": f"Bearer {other_token}"}
    assert not client.get(GUEST, headers=other_headers).json()["requests"]
    assert client.post(f"/api/v1/rooms/{staff['room_id']}/checkout").status_code == 200
    assert client.get(GUEST, headers=headers).status_code == 401
    assert (
        client.post(
            f"{GUEST}/requests/quick",
            json={"kind": "quick", "action": "clean_room", "request_id": "stale"},
            headers=headers,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/booking-events",
            json={
                "event_id": "new-stay",
                "type": "checkin",
                "room": "101",
                "occurred_at": (datetime.now(UTC) + timedelta(seconds=1)).isoformat(),
            },
        ).status_code
        == 200
    )
    assert client.get(GUEST, headers=headers).status_code == 401
