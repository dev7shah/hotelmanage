from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import BookingEvent, GuestNote, Room, Task, TaskStatus, TaskType
from app.schemas import BookingEventIn
from app.seed import reset_and_seed
from app.services import booking_events
from tests.conftest import BOOKING_KEY, TestSessionLocal

URL = "/api/v1/booking-events"
EVENT_TIME = "2027-01-10T10:00:00Z"


def _post(client: TestClient, event_id: str, kind: str, room: str, at: str = EVENT_TIME):
    return client.post(
        URL,
        json={"event_id": event_id, "type": kind, "room": room, "occurred_at": at},
        headers={"Authorization": f"Bearer {BOOKING_KEY}"},
    )


def _room(client: TestClient, number: str) -> dict:
    return next(room for room in client.get("/api/v1/rooms").json() if room["number"] == number)


def test_invalid_booking_payload_cannot_change_a_room(client: TestClient) -> None:
    before = _room(client, "101")
    assert _post(client, "invalid-type", "cancel", "101").status_code == 422
    assert _post(client, "invalid-time", "checkout", "101", "not-a-date").status_code == 422
    after = _room(client, "101")
    assert after["status"] == before["status"]
    assert after["current_stay_id"] == before["current_stay_id"]
    assert after["active_turnover_task"] == before["active_turnover_task"]


def test_butler_sample_updates(client: TestClient, db_session: Session) -> None:
    sequence = [
        ("e1", "checkout", "101", EVENT_TIME, "applied"),
        ("e1", "checkout", "101", EVENT_TIME, "duplicate"),
        ("e2", "checkin", "102", "2027-01-10T14:00:00Z", "applied"),
        ("e3", "checkout", "102", "2027-01-10T09:00:00Z", "ignored_stale"),
    ]
    for event_id, kind, room, occurred_at, outcome in sequence:
        response = _post(client, event_id, kind, room, occurred_at)
        assert response.status_code == 200
        assert response.json()["outcome"] == outcome

    room101, room102 = _room(client, "101"), _room(client, "102")
    assert room101["status"] == "dirty"
    assert [(task["type"], task["status"]) for task in room101["pending_tasks"]] == [
        ("turnover_cleaning", "pending")
    ]
    assert room102["status"] == "occupied"
    assert room102["active_turnover_task"] is None
    assert db_session.scalar(select(func.count(BookingEvent.event_id))) == 3
    assert db_session.get(BookingEvent, "e3").processing_result == "ignored_stale"


def test_reused_id_rejects_conflicts_and_accepts_equivalent_offsets(client: TestClient) -> None:
    assert _post(client, "same", "checkout", "101").status_code == 200
    offset = _post(client, "same", "checkout", "101", "2027-01-10T05:00:00-05:00")
    assert offset.json()["outcome"] == "duplicate"
    for kind, room, when in [
        ("checkin", "101", EVENT_TIME),
        ("checkout", "104", EVENT_TIME),
        ("checkout", "999", EVENT_TIME),
        ("checkout", "101", "2027-01-10T10:01:00Z"),
    ]:
        response = _post(client, "same", kind, room, when)
        assert response.status_code == 409
        assert response.json()["code"] == "EVENT_ID_CONFLICT"
    assert _room(client, "104")["status"] == "occupied"
    assert _post(client, "unknown", "checkout", "999").status_code == 404
    assert _post(client, "naive", "checkout", "101", "2027-01-10T10:00:00").status_code == 422


def test_equal_timestamps_converge_on_greatest_event_id(client: TestClient) -> None:
    assert _post(client, "103-a", "checkout", "103").json()["outcome"] == "applied"
    assert _post(client, "103-z", "checkin", "103").json()["outcome"] == "applied"
    assert _post(client, "105-z", "checkin", "105").json()["outcome"] == "applied"
    assert _post(client, "105-a", "checkout", "105").json()["outcome"] == "ignored_stale"
    for number in ("103", "105"):
        room = _room(client, number)
        assert room["status"] == "occupied"
        assert room["active_turnover_task"] is None
        detail = client.get(f"/api/v1/rooms/{room['id']}").json()
        assert detail["tasks"][0]["status"] == "cancelled"


def test_checkout_after_cleaning_does_not_reopen_room(client: TestClient) -> None:
    assert _post(client, "first", "checkout", "101").status_code == 200
    task = _room(client, "101")["active_turnover_task"]
    assert client.post(f"/api/v1/tasks/{task['id']}/complete").status_code == 200
    later = _post(client, "repeat", "checkout", "101", "2027-01-10T11:00:00Z")
    assert later.json()["outcome"] == "ignored_redundant"
    assert later.json()["room_status"] == "ready"
    assert _room(client, "101")["pending_task_count"] == 0
    assert (
        _post(client, "stale", "checkin", "101", "2027-01-10T10:30:00Z").json()["outcome"]
        == "ignored_stale"
    )


def test_new_stay_keeps_history_and_rejects_stale_frontend_checkout(
    client: TestClient, db_session: Session
) -> None:
    before = _room(client, "104")
    assert before["active_notes"] and before["pending_tasks"]
    assert _post(client, "new-guest", "checkin", "104").status_code == 200
    detail = client.get(f"/api/v1/rooms/{before['id']}").json()
    assert detail["current_stay_id"] != before["current_stay_id"]
    assert not detail["active_notes"]
    assert detail["guest_requests"][0]["stay_id"] == before["current_stay_id"]
    assert detail["tasks"][0]["status"] == "cancelled"
    assert db_session.get(GuestNote, before["active_notes"][0]["id"]) is not None
    stale_checkout = client.post(
        f"/api/v1/rooms/{before['id']}/checkout", json={"stay_id": before["current_stay_id"]}
    )
    assert stale_checkout.status_code == 409
    assert stale_checkout.json()["code"] == "STAY_CHANGED"
    assert _room(client, "104")["status"] == "occupied"
    stale_request = client.post(
        "/api/v1/guest-requests",
        json={
            "room_id": before["id"],
            "stay_id": before["current_stay_id"],
            "message": "Two towels please.",
        },
    )
    assert stale_request.status_code == 409
    assert stale_request.json()["code"] == "STAY_CHANGED"
    assert (
        client.get(f"/api/v1/rooms/{before['id']}").json()["guest_requests"]
        == detail["guest_requests"]
    )


def test_concurrent_booking_deliveries_create_one_turnover(db_session: Session) -> None:
    def submit():
        with TestSessionLocal() as session:
            return booking_events.reconcile_booking_event(
                session,
                BookingEventIn(event_id="one", type="checkout", room="101", occurred_at=EVENT_TIME),
            ).outcome

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(submit), pool.submit(submit)
        assert sorted([first.result(timeout=10), second.result(timeout=10)]) == [
            "applied",
            "duplicate",
        ]
    count = db_session.scalar(
        select(func.count(Task.id))
        .join(Room)
        .where(
            Room.number == "101",
            Task.type == TaskType.TURNOVER_CLEANING,
            Task.status == TaskStatus.PENDING,
        )
    )
    assert count == 1


def test_demo_reset_waits_for_in_flight_booking_event(client: TestClient, monkeypatch) -> None:
    has_room_lock, release = Event(), Event()
    original_turnover = booking_events.turn_room_over

    def paused_turnover(db: Session, room: Room, when: datetime) -> None:
        has_room_lock.set()
        assert release.wait(10)
        original_turnover(db, room, when)

    monkeypatch.setattr(booking_events, "turn_room_over", paused_turnover)

    def run_reset() -> None:
        with TestSessionLocal.begin() as db:
            reset_and_seed(db)

    with ThreadPoolExecutor(max_workers=2) as pool:
        event = pool.submit(_post, client, "in-flight", "checkout", "101")
        try:
            assert has_room_lock.wait(10)
            reset = pool.submit(run_reset)
            # A concurrent transaction cannot obtain reset's exclusive lock.
            with TestSessionLocal() as db:
                assert (
                    db.scalar(
                        select(func.pg_try_advisory_xact_lock(booking_events.DEMO_RESET_LOCK_ID))
                    )
                    is False
                )
        finally:
            release.set()
        assert event.result(timeout=10).status_code == 200
        reset.result(timeout=10)

    assert _room(client, "101")["status"] == "occupied"
    with TestSessionLocal() as db:
        assert db.get(BookingEvent, "in-flight") is None
