from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ConflictError
from app.models import (
    GuestNote,
    GuestNoteType,
    GuestRequest,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
    TaskType,
)
from app.services.rooms import checkout_room
from app.services.tasks import complete_task
from tests.conftest import TestSessionLocal


def _room_by_number(rooms: list[dict], number: str) -> dict:
    return next(room for room in rooms if room["number"] == number)


def test_concurrent_completion_changes_turnover_status_once(db_session: Session) -> None:
    room = db_session.scalar(select(Room).where(Room.status == RoomStatus.DIRTY))
    assert room is not None
    task = db_session.scalar(
        select(Task).where(Task.room_id == room.id, Task.type == TaskType.TURNOVER_CLEANING)
    )
    assert task is not None

    def attempt(task_id: int) -> str:
        with TestSessionLocal() as session:
            try:
                return complete_task(session, task_id).room_status
            except ConflictError as exc:
                return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(attempt, (task.id, task.id))) == {"ready", "TASK_NOT_PENDING"}
    db_session.refresh(room)
    db_session.refresh(task)
    assert room.status == RoomStatus.READY
    assert task.status == TaskStatus.COMPLETED


@pytest.mark.parametrize(("duplicate", "sqlstate"), [(True, "23505"), (False, "23503")])
def test_invalid_turnover_rolls_back_room_changes(
    db_session: Session, duplicate: bool, sqlstate: str
) -> None:
    with pytest.raises(IntegrityError) as error, db_session.begin():
        room = db_session.scalar(select(Room).where(Room.status == RoomStatus.DIRTY))
        assert room is not None
        room_id = room.id
        next_arrival = room.next_arrival_at
        room.next_arrival_at = datetime(2031, 1, 1, tzinfo=UTC)
        db_session.flush()
        db_session.add(
            Task(
                room_id=room_id if duplicate else -1,
                type=TaskType.TURNOVER_CLEANING,
                description="Invalid extra turnover",
            )
        )
    assert error.value.orig.sqlstate == sqlstate
    restored = db_session.get(Room, room_id)
    assert restored is not None and restored.next_arrival_at == next_arrival


def test_room_retrieval_and_seeded_data(client: TestClient) -> None:
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok", "database": "ok"}

    rooms_resp = client.get("/api/v1/rooms")
    assert rooms_resp.status_code == 200
    rooms = rooms_resp.json()
    assert len(rooms) == 200
    expected_numbers = sorted(f"{f}{u:02d}" for f in range(1, 21) for u in range(1, 11))
    assert sorted(r["number"] for r in rooms) == expected_numbers

    r101 = _room_by_number(rooms, "101")
    r102 = _room_by_number(rooms, "102")
    r103 = _room_by_number(rooms, "103")
    r104 = _room_by_number(rooms, "104")
    r106 = _room_by_number(rooms, "106")

    assert r101["status"] == RoomStatus.OCCUPIED
    assert r102["status"] == RoomStatus.READY
    assert r103["status"] == RoomStatus.DIRTY
    assert r103["active_turnover_task"]["type"] == TaskType.TURNOVER_CLEANING
    assert r103["assigned_cleaner"] is None
    assert len(r104["active_notes"]) == 1
    assert r104["pending_task_count"] == 1
    assert r106["unresolved_request_count"] == 1

    # Status query filter
    dirty_only = client.get("/api/v1/rooms", params={"status": "dirty"}).json()
    assert len(dirty_only) >= 3
    assert all(r["status"] == RoomStatus.DIRTY for r in dirty_only)
    assert {"103", "105", "108"}.issubset({r["number"] for r in dirty_only})

    # Room detail hydration includes tasks and room guest requests
    detail_resp = client.get(f"/api/v1/rooms/{r104['id']}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["tasks"]) == 1
    assert len(detail["guest_requests"]) == 1
    assert detail["guest_requests"][0]["original_message"].startswith("Can I have extra towels")

    assert client.get("/api/v1/rooms/99999").status_code == 404

    cleaners_resp = client.get("/api/v1/cleaners")
    assert cleaners_resp.status_code == 200
    assert len(cleaners_resp.json()) == 16


def test_successful_checkout_preserves_history_and_cancels_stay_tasks(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r104 = _room_by_number(rooms, "104")

    checkout_url = f"/api/v1/rooms/{r104['id']}/checkout"
    assert client.post(checkout_url).status_code == 422
    checkout_resp = client.post(checkout_url, json={"stay_id": r104["current_stay_id"]})
    assert checkout_resp.status_code == 200
    updated = checkout_resp.json()

    assert updated["status"] == RoomStatus.DIRTY
    assert updated["current_stay_id"] is None
    assert updated["active_notes"] == []
    assert updated["pending_task_count"] == 1
    assert updated["active_turnover_task"]["type"] == TaskType.TURNOVER_CLEANING
    assert updated["active_turnover_task"]["status"] == TaskStatus.PENDING
    assert updated["active_turnover_task"]["stay_id"] is None

    # Historical note, guest request, and cancelled delivery task remain persisted in DB
    all_notes = db_session.scalars(select(GuestNote).where(GuestNote.room_id == r104["id"])).all()
    assert len(all_notes) == 1
    all_requests = db_session.scalars(
        select(GuestRequest).where(GuestRequest.room_id == r104["id"])
    ).all()
    assert len(all_requests) == 1

    all_tasks = db_session.scalars(select(Task).where(Task.room_id == r104["id"])).all()
    cancelled = [t for t in all_tasks if t.type == TaskType.AMENITY_DELIVERY]
    assert len(cancelled) == 1
    assert cancelled[0].status == TaskStatus.CANCELLED


def test_repeated_checkout_returns_conflict_and_preserves_one_task(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r101 = _room_by_number(rooms, "101")

    first = client.post(
        f"/api/v1/rooms/{r101['id']}/checkout", json={"stay_id": r101["current_stay_id"]}
    )
    assert first.status_code == 200

    second = client.post(
        f"/api/v1/rooms/{r101['id']}/checkout", json={"stay_id": r101["current_stay_id"]}
    )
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
                checkout_room(session, r101["id"], r101["current_stay_id"])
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


def test_cleaner_assignment_reassignment_and_unassignment(client: TestClient) -> None:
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

    # Unassign cleaner
    unassign_resp = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": None},
    )
    assert unassign_resp.status_code == 200
    assert unassign_resp.json()["assigned_cleaner_id"] is None
    assert client.get(f"/api/v1/rooms/{r103['id']}").json()["assigned_cleaner"] is None

    # Reassigning occupied room task preserves active guest notes
    client.patch(
        f"/api/v1/tasks/{delivery_task_id}/assignment",
        json={"cleaner_id": cleaners[2]["id"]},
    )
    refreshed_104 = client.get(f"/api/v1/rooms/{r104['id']}").json()
    assert len(refreshed_104["active_notes"]) == 1


def test_invalid_cleaner_assignment(client: TestClient) -> None:
    rooms = client.get("/api/v1/rooms").json()
    cleaners = client.get("/api/v1/cleaners").json()
    r103 = _room_by_number(rooms, "103")
    turnover_task_id = r103["active_turnover_task"]["id"]

    missing_cleaner = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": 99999},
    )
    assert missing_cleaner.status_code == 404
    assert missing_cleaner.json()["code"] == "CLEANER_NOT_FOUND"

    missing_task = client.patch(
        "/api/v1/tasks/99999/assignment",
        json={"cleaner_id": cleaners[0]["id"]},
    )
    assert missing_task.status_code == 404
    assert missing_task.json()["code"] == "TASK_NOT_FOUND"

    # Complete the task, then confirm reassignment returns 409 Conflict
    assert client.post(f"/api/v1/tasks/{turnover_task_id}/complete").status_code == 200
    late_assign = client.patch(
        f"/api/v1/tasks/{turnover_task_id}/assignment",
        json={"cleaner_id": cleaners[0]["id"]},
    )
    assert late_assign.status_code == 409
    assert late_assign.json()["code"] == "TASK_NOT_PENDING"


def test_turnover_completion_and_service_task_completion(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    cleaners = client.get("/api/v1/cleaners").json()
    r101 = _room_by_number(rooms, "101")
    r104 = _room_by_number(rooms, "104")

    # Add a stayover_cleaning task on room 104 alongside its amenity_delivery task
    stayover = Task(
        room_id=r104["id"],
        stay_id=r104["current_stay_id"],
        type=TaskType.STAYOVER_CLEANING,
        description="Tidy bedroom",
        status=TaskStatus.PENDING,
    )
    db_session.add(stayover)
    db_session.commit()
    db_session.refresh(stayover)

    # Completing amenity delivery leaves room occupied
    delivery_task_id = r104["pending_tasks"][0]["id"]
    delivery_done = client.post(f"/api/v1/tasks/{delivery_task_id}/complete")
    assert delivery_done.status_code == 200
    assert delivery_done.json()["room_status"] == RoomStatus.OCCUPIED
    assert delivery_done.json()["task"]["completed_at"] is not None

    # Completing stayover cleaning also leaves room occupied
    stayover_done = client.post(f"/api/v1/tasks/{stayover.id}/complete")
    assert stayover_done.status_code == 200
    assert stayover_done.json()["room_status"] == RoomStatus.OCCUPIED

    # Full turnover flow on room 101: checkout -> assign -> complete -> ready
    checked_out = client.post(
        f"/api/v1/rooms/{r101['id']}/checkout", json={"stay_id": r101["current_stay_id"]}
    ).json()
    turnover_id = checked_out["active_turnover_task"]["id"]
    client.patch(
        f"/api/v1/tasks/{turnover_id}/assignment",
        json={"cleaner_id": cleaners[0]["id"]},
    )

    complete_resp = client.post(f"/api/v1/tasks/{turnover_id}/complete")
    assert complete_resp.status_code == 200
    assert complete_resp.json()["room_status"] == RoomStatus.READY
    assert complete_resp.json()["task"]["status"] == TaskStatus.COMPLETED
    assert complete_resp.json()["task"]["completed_at"] is not None


def test_invalid_state_transitions(client: TestClient, db_session: Session) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r102 = _room_by_number(rooms, "102")  # ready
    r104 = _room_by_number(rooms, "104")  # occupied with pending delivery task
    r109 = _room_by_number(rooms, "109")  # occupied

    # Cannot check out a ready or unknown room
    ready_checkout = client.post(
        f"/api/v1/rooms/{r102['id']}/checkout", json={"stay_id": "inactive-stay"}
    )
    assert ready_checkout.status_code == 409
    assert ready_checkout.json()["code"] == "ROOM_NOT_OCCUPIED"
    assert (
        client.post("/api/v1/rooms/99999/checkout", json={"stay_id": "unknown-stay"}).status_code
        == 404
    )

    # Completing cancelled task (cancelled on checkout) returns 409
    delivery_task_id = r104["pending_tasks"][0]["id"]
    assert (
        client.post(
            f"/api/v1/rooms/{r104['id']}/checkout", json={"stay_id": r104["current_stay_id"]}
        ).status_code
        == 200
    )
    cancelled_complete = client.post(f"/api/v1/tasks/{delivery_task_id}/complete")
    assert cancelled_complete.status_code == 409
    assert cancelled_complete.json()["code"] == "TASK_NOT_PENDING"

    # Stale turnover task on an occupied room cannot mark it ready
    stale_turnover = Task(
        room_id=r109["id"],
        stay_id=None,
        type=TaskType.TURNOVER_CLEANING,
        description="Stale turnover cleaning",
        status=TaskStatus.PENDING,
    )
    db_session.add(stale_turnover)
    db_session.commit()
    db_session.refresh(stale_turnover)

    stale_resp = client.post(f"/api/v1/tasks/{stale_turnover.id}/complete")
    assert stale_resp.status_code == 409
    assert stale_resp.json()["code"] == "ROOM_NOT_DIRTY"
    assert client.get(f"/api/v1/rooms/{r109['id']}").json()["status"] == RoomStatus.OCCUPIED

    assert client.post("/api/v1/tasks/99999/complete").status_code == 404


def test_previous_stay_and_expired_notes_are_not_visible_on_active_room(
    client: TestClient, db_session: Session
) -> None:
    rooms = client.get("/api/v1/rooms").json()
    r104 = _room_by_number(rooms, "104")
    prior_stay_id = r104["current_stay_id"]

    # Add an already-expired note to room 104's current stay and confirm it is hidden
    expired_note = GuestNote(
        room_id=r104["id"],
        stay_id=prior_stay_id,
        type=GuestNoteType.SKIP_CLEANING,
        content="Expired yesterday skip note",
        valid_until=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.add(expired_note)
    db_session.commit()

    before_checkout = client.get(f"/api/v1/rooms/{r104['id']}").json()
    assert [n["content"] for n in before_checkout["active_notes"]] == [
        "Skip routine cleaning today"
    ]

    # Check out and finish cleaning, then simulate a brand new stay checking in
    dirty_104 = client.post(
        f"/api/v1/rooms/{r104['id']}/checkout", json={"stay_id": r104["current_stay_id"]}
    ).json()
    assert dirty_104["active_notes"] == []
    assert (
        client.post(f"/api/v1/tasks/{dirty_104['active_turnover_task']['id']}/complete").status_code
        == 200
    )

    room_obj = db_session.get(Room, r104["id"])
    assert room_obj is not None
    room_obj.status = RoomStatus.OCCUPIED
    room_obj.current_stay_id = "stay_next_guest_999"
    db_session.commit()

    # New stay must NOT inherit previous guest's notes, though DB preserves historical records
    new_stay_detail = client.get(f"/api/v1/rooms/{r104['id']}").json()
    assert new_stay_detail["active_notes"] == []
    preserved = db_session.scalars(select(GuestNote).where(GuestNote.room_id == r104["id"])).all()
    assert len(preserved) == 2
