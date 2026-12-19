from datetime import UTC, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import seed
from app.api import rooms as rooms_api
from app.config import Settings
from app.models import Room
from app.services import rooms

HOTEL = ZoneInfo("Europe/London")
# In BST, London has rolled over to October 24 while UTC is still October 23.
NOW = datetime(2026, 10, 23, 23, 15, tzinfo=UTC)


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)


def test_arrival_label_uses_local_date_at_dst_boundary() -> None:
    hotel_now = NOW.astimezone(HOTEL)
    same_day = datetime(2026, 10, 24, 22, 59, tzinfo=UTC).astimezone(HOTEL)
    next_day = datetime(2026, 10, 24, 23, tzinfo=UTC).astimezone(HOTEL)
    expired = datetime(2026, 10, 23, 22, 59, tzinfo=UTC).astimezone(HOTEL)
    assert rooms._arrival_label(same_day, hotel_now) == "Check-in today at 23:59"
    assert rooms._arrival_label(next_day, hotel_now) == "Check-in tomorrow at 00:00"
    assert rooms._arrival_label(expired, hotel_now) is None


def test_room_priority_and_stable_order(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    monkeypatch.setattr(rooms, "datetime", FrozenClock)
    monkeypatch.setattr(rooms_api, "datetime", FrozenClock)
    monkeypatch.setattr(rooms, "get_settings", lambda: SimpleNamespace(hotel_tz=HOTEL))
    by_number = {room.number: room for room in db_session.scalars(select(Room))}
    for room in by_number.values():
        if room.floor > 1:
            room.next_arrival_at = None
    by_number["102"].next_arrival_at = datetime(2026, 10, 24, 23, tzinfo=UTC)
    by_number["107"].next_arrival_at = datetime(2026, 10, 24, 22, 59, tzinfo=UTC)
    by_number["110"].next_arrival_at = datetime(2026, 10, 24, 22, 59, tzinfo=UTC)
    by_number["103"].next_arrival_at = datetime(2026, 10, 23, 22, 59, tzinfo=UTC)
    by_number["105"].next_arrival_at = datetime(2026, 10, 24, 22, tzinfo=UTC)
    by_number["108"].next_arrival_at = None
    db_session.commit()

    ready = client.get("/api/v1/rooms", params={"status": "ready"}).json()
    ready_f1 = [room for room in ready if room["floor"] == 1]
    assert [room["number"] for room in ready_f1] == ["107", "110", "102"]
    assert [room["is_arriving_today"] for room in ready_f1] == [True, True, False]
    assert ready_f1[0]["arrival_label"] == "Check-in today at 23:59"
    assert ready_f1[-1]["arrival_label"] == "Check-in tomorrow at 00:00"
    details = client.get(f"/api/v1/rooms/{ready_f1[0]['id']}").json()
    assert details["arrival_label"] == ready_f1[0]["arrival_label"]
    dirty = client.get("/api/v1/rooms", params={"status": "dirty"}).json()
    dirty_f1 = [room for room in dirty if room["floor"] == 1]
    assert [room["number"] for room in dirty_f1] == ["105", "103", "108"]
    assert dirty_f1[1]["arrival_label"] is None


def test_reset_reseeds_arrivals_for_current_hotel_day(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(rooms, "datetime", FrozenClock)
    monkeypatch.setattr(rooms_api, "datetime", FrozenClock)
    monkeypatch.setattr(seed, "datetime", FrozenClock)
    settings = Settings(hotel_timezone=HOTEL.key, hotel_checkin_time=time(16))
    monkeypatch.setattr(rooms, "get_settings", lambda: settings)
    monkeypatch.setattr(seed, "get_settings", lambda: settings)
    assert client.post("/api/v1/demo/reset", json={"confirm": True}).status_code == 200
    board = {room["number"]: room for room in client.get("/api/v1/rooms").json()}
    for number in ("102", "103", "105"):
        assert board[number]["arrival_label"] == "Check-in today at 16:00"
        assert datetime.fromisoformat(board[number]["next_arrival_at"]).astimezone(UTC).hour == 15
    for number in ("107", "108"):
        assert board[number]["arrival_label"] == "Check-in tomorrow at 16:00"
        assert datetime.fromisoformat(board[number]["next_arrival_at"]).astimezone(UTC).hour == 16


def test_room_list_clock_metadata_matches_snapshot_used_for_priority(monkeypatch) -> None:
    class MidnightClock(datetime):
        reading = iter(
            [datetime(2026, 10, 24, 22, 59, 59, tzinfo=UTC), datetime(2026, 10, 24, 23, tzinfo=UTC)]
        )

        @classmethod
        def now(cls, tz=None):
            return next(cls.reading).astimezone(tz)

    monkeypatch.setattr(rooms_api, "datetime", MidnightClock)
    settings = Settings(
        hotel_timezone=HOTEL.key, hotel_checkin_time=time(16), hotel_checkout_time=time(10, 30)
    )
    monkeypatch.setattr(rooms_api, "get_settings", lambda: settings)
    response = Response()

    with Session() as session:

        def list_rooms(db, *, status, now_utc):
            assert db is session
            assert status is None
            assert now_utc.astimezone(HOTEL).day == 24
            return []

        monkeypatch.setattr(rooms, "list_rooms", list_rooms)
        assert rooms_api.get_rooms(response, session) == []

    assert response.headers["x-hotel-timezone"] == HOTEL.key
    snapshot = datetime.fromisoformat(response.headers["x-board-snapshot-time"])
    server = datetime.fromisoformat(response.headers["x-server-time"])
    assert snapshot.astimezone(HOTEL).day == 24
    assert server.astimezone(HOTEL).day == 25
    assert response.headers["x-hotel-checkin-time"] == "16:00"
    assert response.headers["x-hotel-checkout-time"] == "10:30"


def test_preferences_expire_at_exclusive_london_midnight() -> None:
    assert seed.hotel_day_end_utc(NOW, HOTEL.key) == datetime(2026, 10, 24, 23, tzinfo=UTC)
    winter_day = datetime(2026, 10, 25, 10, tzinfo=UTC)
    assert seed.hotel_day_end_utc(winter_day, HOTEL.key) == datetime(2026, 10, 26, tzinfo=UTC)
