from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.extractor import AIExtractionResult, ExtractedTask
from app.api.deps import get_extractor
from app.main import app
from app.models import GuestNote, GuestRequest, GuestRequestStatus, Room, RoomStatus, Task
from app.seed import reset_and_seed
from tests.conftest import TestSessionLocal


def _room_by_number(rooms: list[dict], number: str) -> dict:
    return next(r for r in rooms if r["number"] == number)


def test_demo_reset_requires_confirmation_and_restores_seeded_state(
    client: TestClient, db_session: Session
) -> None:
    # Missing or false confirm fails validation cleanly
    assert client.post("/api/v1/demo/reset", json={}).status_code == 422
    assert client.post("/api/v1/demo/reset", json={"confirm": False}).status_code == 422

    # Mutate demo state: check out Room 101 and assign cleaner on Room 103
    rooms_before = client.get("/api/v1/rooms").json()
    r101 = _room_by_number(rooms_before, "101")
    cleaners = client.get("/api/v1/cleaners").json()
    assert (
        client.post(
            f"/api/v1/rooms/{r101['id']}/checkout", json={"stay_id": r101["current_stay_id"]}
        ).status_code
        == 200
    )
    r103 = _room_by_number(rooms_before, "103")
    assert (
        client.patch(
            f"/api/v1/tasks/{r103['active_turnover_task']['id']}/assignment",
            json={"cleaner_id": cleaners[0]["id"]},
        ).status_code
        == 200
    )

    reset_resp = client.post("/api/v1/demo/reset", json={"confirm": True})
    assert reset_resp.status_code == 200
    body = reset_resp.json()
    assert body["status"] == "reset"
    assert body["rooms_seeded"] == 200
    assert body["cleaners_seeded"] == 16

    rooms_after = client.get("/api/v1/rooms").json()
    expected_numbers = sorted(f"{f}{u:02d}" for f in range(1, 21) for u in range(1, 11))
    assert sorted(r["number"] for r in rooms_after) == expected_numbers
    r101_after = _room_by_number(rooms_after, "101")
    r103_after = _room_by_number(rooms_after, "103")
    r104_after = _room_by_number(rooms_after, "104")
    r106_after = _room_by_number(rooms_after, "106")

    assert r101_after["status"] == RoomStatus.OCCUPIED
    assert r101_after["id"] != r101["id"]
    assert r101_after["current_stay_id"] != r101["current_stay_id"]
    assert r103_after["status"] == RoomStatus.DIRTY
    assert r103_after["assigned_cleaner"] is None
    assert r104_after["pending_task_count"] == 1
    assert len(r104_after["active_notes"]) == 1
    assert r106_after["unresolved_request_count"] == 1


def test_late_ai_response_after_demo_reset_cannot_mutate_fresh_rooms(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r101 = _room_by_number(rooms, "101")

    class ResetMidCallExtractor:
        def extract(self, message: str) -> AIExtractionResult:
            resp = client.post("/api/v1/demo/reset", json={"confirm": True})
            assert resp.status_code == 200
            return AIExtractionResult(
                tasks=[
                    ExtractedTask(
                        type="amenity_delivery",
                        description="Deliver extra towels",
                        quantity=2,
                        source_excerpt="2 extra towels",
                    )
                ],
                needs_review=False,
            )

    app.dependency_overrides[get_extractor] = lambda: ResetMidCallExtractor()

    conflict_resp = client.post(
        "/api/v1/guest-requests",
        json={
            "room_id": r101["id"],
            "stay_id": r101["current_stay_id"],
            "message": "Please bring 2 extra towels",
        },
    )
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["code"] == "DEMO_RESET_CONFLICT"

    # Freshly seeded Room 101 stays clean of any stale tasks, notes, or guest requests
    fresh_rooms = client.get("/api/v1/rooms").json()
    fresh_101 = _room_by_number(fresh_rooms, "101")
    assert fresh_101["pending_task_count"] == 0
    assert fresh_101["active_notes"] == []
    assert fresh_101["unresolved_request_count"] == 0

    total_notes = db_session.scalar(select(func.count(GuestNote.id)))
    total_reqs = db_session.scalar(select(func.count(GuestRequest.id)))
    assert total_notes >= 1
    assert total_reqs >= 2
    assert (
        db_session.scalar(
            select(func.count(GuestRequest.id)).where(
                GuestRequest.room_id == fresh_101["id"],
            )
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(GuestRequest.id)).where(
                GuestRequest.status == GuestRequestStatus.RECEIVED
            )
        )
        == 0
    )


def test_concurrent_demo_resets_serialize_without_conflicts(db_session: Session) -> None:
    def run_reset() -> None:
        with TestSessionLocal() as session:
            with session.begin():
                reset_and_seed(session)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(run_reset) for _ in range(4)]
        for f in futures:
            f.result()

    db_session.expire_all()
    assert db_session.scalar(select(func.count(Room.id))) == 200
    dirty_count = db_session.scalar(
        select(func.count(Room.id)).where(Room.status == RoomStatus.DIRTY)
    )
    pending_turnovers = db_session.scalar(
        select(func.count(Task.id)).where(
            Task.type == "turnover_cleaning",
            Task.status == "pending",
        )
    )
    assert dirty_count == pending_turnovers
