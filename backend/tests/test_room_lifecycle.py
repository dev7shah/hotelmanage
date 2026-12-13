from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ConflictError
from app.models import GuestNote, RoomStatus, Task, TaskStatus, TaskType
from app.services.rooms import checkout_room
from tests.conftest import TestSessionLocal


def _room_by_number(rooms: list[dict], number: str) -> dict:
    return next(room for room in rooms if room["number"] == number)


def test_list_rooms_and_cleaners(client: TestClient) -> None:
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok", "database": "ok"}

    rooms_resp = client.get("/api/v1/rooms")
    assert rooms_resp.status_code == 200
    rooms = rooms_resp.json()
    assert len(rooms) == 10
    assert [r["number"] for r in rooms] == [str(n) for n in range(101, 111)]

    r101 = _room_by_number(rooms, "101")
    r102 = _room_by_number(rooms, "102")
    r103 = _room_by_number(rooms, "103")
    r104 = _room_by_number(rooms, "104")

    assert r101["status"] == RoomStatus.OCCUPIED
    assert r102["status"] == RoomStatus.READY
    assert r103["status"] == RoomStatus.DIRTY
    assert r103["active_turnover_task"]["type"] == TaskType.TURNOVER_CLEANING
    assert r103["assigned_cleaner"] is None
    assert len(r104["active_notes"]) == 1
    assert r104["pending_task_count"] == 1

    detail_resp = client.get(f"/api/v1/rooms/{r104['id']}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["tasks"]) == 1

    cleaners_resp = client.get("/api/v1/cleaners")
    assert cleaners_resp.status_code == 200
    assert len(cleaners_resp.json()) == 4


def test_checkout_creates_single_turnover_and_clears_stay_context(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r104 = _room_by_number(rooms, "104")

    checkout_resp = client.post(f"/api/v1/rooms/{r104['id']}/checkout")
    assert checkout_resp.status_code == 200
    updated = checkout_resp.json()

    assert updated["status"] == RoomStatus.DIRTY
    assert updated["current_stay_id"] is None
    assert updated["active_notes"] == []
    assert updated["pending_task_count"] == 1
    assert updated["active_turnover_task"]["type"] == TaskType.TURNOVER_CLEANING
    assert updated["active_turnover_task"]["status"] == TaskStatus.PENDING

    # Prior note and cancelled delivery task are preserved in DB history
    all_notes = db_session.scalars(select(GuestNote).where(GuestNote.room_id == r104["id"])).all()
    assert len(all_notes) == 1
    all_tasks = db_session.scalars(select(Task).where(Task.room_id == r104["id"])).all()
    cancelled = [t for t in all_tasks if t.type == TaskType.AMENITY_DELIVERY]
    assert len(cancelled) == 1
    assert cancelled[0].status == TaskStatus.CANCELLED


def test_repeated_checkout_returns_conflict_and_preserves_one_task(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r101 = _room_by_number(rooms, "101")

    first = client.post(f"/api/v1/rooms/{r101['id']}/checkout")
    assert first.status_code == 200

    second = client.post(f"/api/v1/rooms/{r101['id']}/checkout")
    assert second.status_code == 409
    assert second.json()["code"] == "ROOM_NOT_OCCUPIED"

    turnover_tasks = db_session.scalars(
        select(Task).where(
            Task.room_id == r101["id"],
            Task.type == TaskType.TURNOVER_CLEANING,
            Task.status == TaskStatus.PENDING,
        )
    ).all()
    assert len(turnover_tasks) == 1


def test_concurrent_checkouts_create_exactly_one_turnover_task(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r101 = _room_by_number(rooms, "101")

    def attempt_checkout() -> str:
        with TestSessionLocal() as session:
            try:
                checkout_room(session, r101["id"])
                return "ok"
            except ConflictError:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: attempt_checkout(), range(2)))

    assert sorted(outcomes) == ["conflict", "ok"]
    turnover_tasks = db_session.scalars(
        select(Task).where(
            Task.room_id == r101["id"],
            Task.type == TaskType.TURNOVER_CLEANING,
            Task.status == TaskStatus.PENDING,
        )
    ).all()
    assert len(turnover_tasks) == 1


def test_assign_and_reassign_cleaner_preserves_room_status_and_notes(client: TestClient) -> None:
    rooms = client.get("/api/v1/rooms").json()
    cleaners = client.get("/api/v1/cleaners").json()
    r103 = _room_by_number(rooms, "103")
    r104 = _room_by_number(rooms, "104")
    turnover_task_id = r103["active_turnover_task"]["id"]
    delivery_task_id = r104["pending_tasks"][0]["id"]

    # Assign cleaner to dirty room turnover task
    assign_resp = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": cleaners[0]["id"]},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["assigned_cleaner_id"] == cleaners[0]["id"]

    # Reassign to another cleaner
    reassign_resp = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": cleaners[1]["id"]},
    )
    assert reassign_resp.status_code == 200
    assert reassign_resp.json()["assigned_cleaner_name"] == cleaners[1]["name"]

    # Room remains dirty and task remains pending
    refreshed_103 = client.get(f"/api/v1/rooms/{r103['id']}").json()
    assert refreshed_103["status"] == RoomStatus.DIRTY
    assert refreshed_103["assigned_cleaner"]["id"] == cleaners[1]["id"]

    # Reassigning occupied room task preserves active guest notes
    client.patch(
        f"/api/v1/tasks/{delivery_task_id}/assignment",
        json={"cleaner_id": cleaners[2]["id"]},
    )
    refreshed_104 = client.get(f"/api/v1/rooms/{r104['id']}").json()
    assert len(refreshed_104["active_notes"]) == 1

    # Invalid cleaner returns 404
    missing = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": 99999},
    )
    assert missing.status_code == 404


def test_turnover_completion_marks_room_ready_and_delivery_does_not(client: TestClient) -> None:
    rooms = client.get("/api/v1/rooms").json()
    cleaners = client.get("/api/v1/cleaners").json()
    r101 = _room_by_number(rooms, "101")
    r104 = _room_by_number(rooms, "104")

    # Completing amenity delivery on occupied room 104 leaves status occupied
    delivery_task_id = r104["pending_tasks"][0]["id"]
    delivery_done = client.post(f"/api/v1/tasks/{delivery_task_id}/complete")
    assert delivery_done.status_code == 200
    assert delivery_done.json()["room_status"] == RoomStatus.OCCUPIED

    # Full room 101 turnover flow: checkout -> assign -> complete -> ready
    checked_out = client.post(f"/api/v1/rooms/{r101['id']}/checkout").json()
    turnover_id = checked_out["active_turnover_task"]["id"]

    client.patch(
        f"/api/v1/tasks/{turnover_id}/assignment",
        json={"cleaner_id": cleaners[0]["id"]},
    )

    complete_resp = client.post(f"/api/v1/tasks/{turnover_id}/complete")
    assert complete_resp.status_code == 200
    assert complete_resp.json()["room_status"] == RoomStatus.READY
    assert complete_resp.json()["task"]["status"] == TaskStatus.COMPLETED

    # Repeating completion returns 409 Conflict
    repeat_complete = client.post(f"/api/v1/tasks/{turnover_id}/complete")
    assert repeat_complete.status_code == 409

    # Assigning a cleaner to a completed task returns 409 Conflict
    late_assign = client.patch(
        f"/api/v1/tasks/{turnover_id}/assignment",
        json={"cleaner_id": cleaners[1]["id"]},
    )
    assert late_assign.status_code == 409
