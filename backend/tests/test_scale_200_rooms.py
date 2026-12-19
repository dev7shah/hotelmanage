from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Cleaner,
    GuestNote,
    GuestRequest,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
    TaskType,
)
from app.seed import seed_if_empty
from app.services.tasks import bulk_assign_tasks
from tests.conftest import TestSessionLocal


def test_200_room_seed_floors_cleaners_and_dirty_turnover_invariant(
    client: TestClient, db_session: Session
) -> None:
    overview = client.get("/api/v1/rooms/overview").json()
    assert overview["total_rooms"] == 200
    assert len(overview["floors"]) == 20
    for floor_idx, floor_summary in enumerate(overview["floors"], start=1):
        assert floor_summary["floor"] == floor_idx
        assert floor_summary["total"] == 10

    assert overview["occupied_rooms"] + overview["dirty_rooms"] + overview["ready_rooms"] == 200
    assert overview["overdue_rooms"] > 0
    assert overview["unassigned_dirty_rooms"] >= 5

    board = client.get("/api/v1/rooms/board").json()
    assert board["total"] == 200
    assert len(board["rooms"]) == 200
    for floor_idx in range(1, 21):
        floor_rooms = [r for r in board["rooms"] if r["floor"] == floor_idx]
        assert sorted(r["number"] for r in floor_rooms) == sorted(
            f"{floor_idx}{u:02d}" for u in range(1, 11)
        )

    # Every dirty room has exactly one pending turnover task.
    dirty_ids = set(
        db_session.scalars(select(Room.id).where(Room.status == RoomStatus.DIRTY)).all()
    )
    turnover_room_ids = list(
        db_session.scalars(
            select(Task.room_id).where(
                Task.type == TaskType.TURNOVER_CLEANING,
                Task.status == TaskStatus.PENDING,
            )
        ).all()
    )
    assert len(turnover_room_ids) == len(dirty_ids)
    assert set(turnover_room_ids) == dirty_ids

    cleaners = client.get("/api/v1/cleaners").json()
    assert len(cleaners) == 16


def test_idempotent_expansion_preserves_existing_rooms_and_data(
    db_session: Session,
) -> None:
    # Simulate an existing 10-room database (Floor 1 only) with custom stay state.
    r101 = db_session.scalar(select(Room).where(Room.number == "101"))
    assert r101 is not None
    original_stay_id = r101.current_stay_id
    r101.room_type = "Presidential Demo King"
    custom_note = GuestNote(
        room_id=r101.id,
        stay_id=original_stay_id or "stay_preserved",
        type="preference",
        content="Preserve this existing note during expansion",
    )
    db_session.add(custom_note)
    db_session.execute(delete(Room).where(Room.floor > 1))
    db_session.commit()

    assert db_session.scalar(select(func.count(Room.id))) == 10

    with TestSessionLocal() as session:
        with session.begin():
            changed = seed_if_empty(session)
            assert changed is True

    with TestSessionLocal() as session:
        with session.begin():
            changed_again = seed_if_empty(session)
            assert changed_again is False

    db_session.expire_all()
    assert db_session.scalar(select(func.count(Room.id))) == 200
    assert db_session.scalar(select(func.count(Cleaner.id))) == 16

    r101_after = db_session.scalar(select(Room).where(Room.number == "101"))
    assert r101_after is not None
    assert r101_after.current_stay_id == original_stay_id
    assert r101_after.room_type == "Presidential Demo King"
    notes_101 = db_session.scalars(select(GuestNote).where(GuestNote.room_id == r101.id)).all()
    assert any(n.content == "Preserve this existing note during expansion" for n in notes_101)


def test_room_filtering_and_pagination(client: TestClient) -> None:
    floor4 = client.get("/api/v1/rooms/board", params={"floor": 4}).json()
    assert floor4["total"] == 10
    assert all(r["floor"] == 4 for r in floor4["rooms"])

    floor4_unassigned_dirty = client.get(
        "/api/v1/rooms/board",
        params={"floor": 4, "status": "dirty", "unassigned": "true"},
    ).json()
    assert floor4_unassigned_dirty["total"] >= 5
    assert all(
        r["floor"] == 4 and r["status"] == "dirty" and r["has_unassigned_cleaning"]
        for r in floor4_unassigned_dirty["rooms"]
    )

    search_resp = client.get("/api/v1/rooms/board", params={"search": "200"}).json()
    assert search_resp["total"] == 9
    assert sorted(r["number"] for r in search_resp["rooms"]) == [f"200{i}" for i in range(1, 10)]

    overdue_resp = client.get("/api/v1/rooms/board", params={"overdue": "true"}).json()
    assert overdue_resp["total"] > 0
    assert all(r["is_overdue"] and r["status"] == "dirty" for r in overdue_resp["rooms"])

    pending_req_resp = client.get(
        "/api/v1/rooms/board", params={"has_pending_requests": "true"}
    ).json()
    assert pending_req_resp["total"] > 0
    assert all(r["has_pending_guest_request"] for r in pending_req_resp["rooms"])

    page1 = client.get("/api/v1/rooms/list", params={"limit": 25, "offset": 0}).json()
    page2 = client.get("/api/v1/rooms/list", params={"limit": 25, "offset": 25}).json()
    assert page1["total"] == 200
    assert page2["total"] == 200
    assert len(page1["items"]) == 25
    assert len(page2["items"]) == 25
    ids1 = {item["id"] for item in page1["items"]}
    ids2 = {item["id"] for item in page2["items"]}
    assert ids1.isdisjoint(ids2)


def test_task_filtering_pagination_and_deterministic_priority_sorting(
    client: TestClient, db_session: Session
) -> None:
    page1 = client.get(
        "/api/v1/tasks", params={"status": "pending", "limit": 15, "offset": 0}
    ).json()
    page2 = client.get(
        "/api/v1/tasks", params={"status": "pending", "limit": 15, "offset": 15}
    ).json()
    assert page1["total"] == page1["summary"]["total_pending"]
    assert (
        page1["summary"]["unassigned"] + page1["summary"]["assigned"]
        == page1["summary"]["total_pending"]
    )
    assert len(page1["items"]) == 15
    assert {t["id"] for t in page1["items"]}.isdisjoint({t["id"] for t in page2["items"]})

    # Priority ranks are monotonically non-decreasing across paginated results.
    combined_ranks = [t["priority_rank"] for t in page1["items"] + page2["items"]]
    assert combined_ranks == sorted(combined_ranks)

    # Guest service tasks with no explicit due_at never have an invented arrival deadline.
    amenities = client.get(
        "/api/v1/tasks",
        params={"status": "pending", "type": "amenity_delivery", "limit": 50},
    ).json()
    assert amenities["total"] > 0
    assert all(item["arrival_deadline"] is None for item in amenities["items"])
    assert all(item["priority_tier"] == "high" for item in amenities["items"])

    # Verify floor + unassigned filtering on Floor 4 returns 5 turnover tasks.
    f4_turnovers = client.get(
        "/api/v1/tasks",
        params={
            "status": "pending",
            "floor": 4,
            "type": "turnover_cleaning",
            "unassigned": "true",
        },
    ).json()
    assert f4_turnovers["total"] >= 5
    assert all(
        t["room_floor"] == 4
        and t["type"] == "turnover_cleaning"
        and t["assigned_cleaner_id"] is None
        for t in f4_turnovers["items"]
    )

    # Verify priority ordering: rank 1 (overdue) -> rank 2 (<1h) -> rank 3 (amenity) -> rank 4 -> 5
    ranks_present = {
        item["priority_rank"]
        for item in client.get("/api/v1/tasks", params={"status": "pending", "limit": 100}).json()[
            "items"
        ]
    }
    assert {1, 2, 3, 4, 5}.issubset(ranks_present)


def test_bulk_assignment_validation_atomicity_and_concurrency(
    client: TestClient, db_session: Session
) -> None:
    cleaners = client.get("/api/v1/cleaners").json()
    elena = cleaners[0]
    mateo = cleaners[1]

    f4_tasks = client.get(
        "/api/v1/tasks",
        params={"status": "pending", "floor": 4, "type": "turnover_cleaning", "unassigned": "true"},
    ).json()["items"]
    target_ids = [t["id"] for t in f4_tasks[:5]]
    assert len(target_ids) == 5

    # Successful bulk assignment of 5 Floor 4 tasks
    res = client.patch(
        "/api/v1/tasks/bulk-assignment",
        json={"task_ids": target_ids, "cleaner_id": elena["id"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["updated_count"] == 5
    assert body["cleaner"]["id"] == elena["id"]
    assert all(t["assigned_cleaner_id"] == elena["id"] for t in body["tasks"])

    # Room overview and board synchronize immediately
    f4_board = client.get("/api/v1/rooms/board", params={"floor": 4}).json()
    for tid in target_ids:
        matching_room = next(r for r in f4_board["rooms"] if r["turnover_task_id"] == tid)
        assert matching_room["assigned_cleaner_id"] == elena["id"]
        assert matching_room["has_unassigned_cleaning"] is False

    # Non-existent cleaner returns 404 without altering tasks
    missing_cleaner = client.patch(
        "/api/v1/tasks/bulk-assignment",
        json={"task_ids": target_ids, "cleaner_id": 999999},
    )
    assert missing_cleaner.status_code == 404

    # If ANY task in the batch is completed, the whole batch rolls back with 409 Conflict
    completed_task_id = target_ids[0]
    assert client.post(f"/api/v1/tasks/{completed_task_id}/complete").status_code == 200

    atomic_fail = client.patch(
        "/api/v1/tasks/bulk-assignment",
        json={"task_ids": target_ids, "cleaner_id": mateo["id"]},
    )
    assert atomic_fail.status_code == 409
    assert atomic_fail.json()["code"] == "TASK_NOT_PENDING"

    # Confirm the remaining 4 pending tasks were NOT partially switched to Mateo
    for remaining_id in target_ids[1:]:
        task_obj = db_session.get(Task, remaining_id)
        db_session.refresh(task_obj)
        assert task_obj is not None
        assert task_obj.assigned_cleaner_id == elena["id"]

    # Concurrent bulk assignments in overlapping reverse order serialize cleanly without deadlocks
    pending_four = target_ids[1:]

    def assign_batch(ids: list[int], cleaner_id: int) -> int:
        with TestSessionLocal() as session:
            return bulk_assign_tasks(session, ids, cleaner_id).updated_count

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(assign_batch, pending_four, elena["id"])
        f2 = pool.submit(assign_batch, list(reversed(pending_four)), mateo["id"])
        assert f1.result(timeout=10) == 4
        assert f2.result(timeout=10) == 4

    final_assignees = {
        db_session.scalar(select(Task.assigned_cleaner_id).where(Task.id == tid))
        for tid in pending_four
    }
    assert len(final_assignees) == 1
    assert final_assignees <= {elena["id"], mateo["id"]}


def test_cleaner_workload_and_room_task_synchronization(client: TestClient) -> None:
    before_workload = client.get("/api/v1/cleaners/workload").json()
    assert len(before_workload["cleaners"]) == 16
    elena_before = next(c for c in before_workload["cleaners"] if c["name"] == "Elena Rostova")

    # Find an unassigned dirty room on Floor 4, assign to Elena, then complete turnover
    f4_tasks = client.get(
        "/api/v1/tasks",
        params={"status": "pending", "floor": 4, "type": "turnover_cleaning", "unassigned": "true"},
    ).json()["items"]
    task = f4_tasks[0]

    assert (
        client.patch(
            f"/api/v1/tasks/{task['id']}/assignment",
            json={"cleaner_id": elena_before["id"]},
        ).status_code
        == 200
    )

    mid_workload = client.get("/api/v1/cleaners/workload").json()
    elena_mid = next(c for c in mid_workload["cleaners"] if c["name"] == "Elena Rostova")
    assert elena_mid["pending_count"] == elena_before["pending_count"] + 1
    assert elena_mid["turnover_pending_count"] == elena_before["turnover_pending_count"] + 1
    assert 4 in elena_mid["floors"]

    complete_res = client.post(f"/api/v1/tasks/{task['id']}/complete")
    assert complete_res.status_code == 200
    assert complete_res.json()["room_status"] == "ready"

    after_workload = client.get("/api/v1/cleaners/workload").json()
    elena_after = next(c for c in after_workload["cleaners"] if c["name"] == "Elena Rostova")
    assert elena_after["pending_count"] == elena_before["pending_count"]
    assert elena_after["completed_today_count"] == elena_before["completed_today_count"] + 1

    room_after = client.get(f"/api/v1/rooms/{task['room_id']}").json()
    assert room_after["status"] == "ready"
    assert room_after["pending_task_count"] == 0


def test_simulated_clock_updates_timing_and_priority_without_mutating_db(
    client: TestClient, db_session: Session
) -> None:
    # Pick a dirty room arriving later (e.g. tomorrow) and simulate clock past its arrival.
    r108 = next(
        r
        for r in client.get("/api/v1/rooms/board", params={"floor": 1}).json()["rooms"]
        if r["number"] == "108"
    )
    assert r108["status"] == "dirty"
    assert r108["is_overdue"] is False

    future_at = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    overview_future = client.get("/api/v1/rooms/overview", params={"at": future_at}).json()
    overview_now = client.get("/api/v1/rooms/overview").json()
    assert overview_future["overdue_rooms"] > overview_now["overdue_rooms"]

    board_future = client.get("/api/v1/rooms/board", params={"floor": 1, "at": future_at}).json()
    r108_future = next(r for r in board_future["rooms"] if r["number"] == "108")
    assert r108_future["is_overdue"] is True
    assert r108_future["status"] == "dirty"

    tasks_future = client.get(
        "/api/v1/tasks",
        params={"floor": 1, "status": "pending", "at": future_at},
    ).json()
    t108 = next(t for t in tasks_future["items"] if t["room_number"] == "108")
    assert t108["priority_tier"] == "urgent"
    assert t108["priority_reason"] == "Prep overdue"

    # Simulated clock must NOT mutate real database records or expire stored preferences.
    r108_db = db_session.get(Room, r108["id"])
    assert r108_db is not None and r108_db.status == RoomStatus.DIRTY
    r104_live = next(
        r
        for r in client.get("/api/v1/rooms/board", params={"floor": 1}).json()["rooms"]
        if r["number"] == "104"
    )
    assert r104_live["has_skip_cleaning"] is True
    assert db_session.scalar(select(func.count(GuestRequest.id))) >= 6
