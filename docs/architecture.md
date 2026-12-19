# Housekeeping Operations Architecture

The React + TypeScript frontend consumes one FastAPI service backed by PostgreSQL and Alembic migrations. Staff workflows (`Rooms`, `Tasks`, `Staff`, `Guest Requests`) and the `Guest` demo portal operate on the same transactional database.

## Room-centric vs. task-centric workflows

| Workflow | Primary user goal | Core endpoints |
| --- | --- | --- |
| **Rooms (`/staff/rooms`)** | Track hotel-wide readiness across 20 floors (`101–110` .. `2001–2010`), filter by floor/status/urgency, and inspect individual room stays, preferences, and histories. | `GET /api/v1/rooms/overview`, `GET /api/v1/rooms/board`, `GET /api/v1/rooms/list`, `GET /api/v1/rooms/{id}`, `POST /api/v1/rooms/{id}/checkout` |
| **Tasks (`/staff/tasks`)** | Work a cross-hotel priority queue across all task types (`turnover_cleaning`, `stayover_cleaning`, `amenity_delivery`, `other_housekeeping`), filter via `My Work`, bulk-assign cleaners, and complete work. | `GET /api/v1/tasks`, `PATCH /api/v1/tasks/{id}/assignment`, `PATCH /api/v1/tasks/bulk-assignment`, `POST /api/v1/tasks/{id}/complete` |
| **Staff (`/staff/staff`)** | Compare actual pending turnover/service counts and floor spread across 16 cleaners, spot unassigned backlog, and open any cleaner's assigned queue. | `GET /api/v1/cleaners`, `GET /api/v1/cleaners/workload` |
| **Guest Requests (`/staff/requests`)** | Review unclear, out-of-scope, or failed AI extractions, edit candidate tasks/notes, and approve or dismiss into the shared room/task state. | `GET /api/v1/guest-requests`, `POST /api/v1/guest-requests/{id}/resolve`, `POST /api/v1/guest-requests/demo` |

## Rooms and tasks state model

| Action | Database change |
| --- | --- |
| Checkout | Clear `current_stay_id`, mark room `dirty`, cancel non-turnover pending tasks, and create one pending `turnover_cleaning` task in one transaction. |
| Assign / bulk-assign | Validate cleaner and pending tasks; lock affected `rooms` then `tasks` in ascending ID order; update `assigned_cleaner_id`. |
| Complete turnover | Mark `turnover_cleaning` complete and transition `dirty` room to `ready` in one transaction. |
| Complete service task | Mark task `completed`; room status remains unchanged (`occupied`). |
| Booking check-in | Mark room `occupied`, generate a new `stay_id`, cancel prior pending tasks, and preserve request/note history. |

Database constraints enforce key invariants:
- `ck_rooms_floor` (`floor >= 1`), `ck_rooms_status`, `ck_tasks_quantity` (`1..50`), `ck_tasks_estimated_minutes` (`1..480`).
- Partial unique index `uq_room_one_pending_turnover` permits at most one pending turnover task per room.
- Booking events use `event_id` primary key idempotency under a shared reset advisory lock (`pg_advisory_xact_lock_shared`), while demo resets take the exclusive advisory lock (`pg_advisory_xact_lock`) and lock rooms by ID before reseeding.

## Hotel-wide overview and server-side pagination

To avoid N+1 queries and heavy payloads across 200 rooms:
1. `GET /api/v1/rooms/overview` executes aggregate `GROUP BY floor` queries on `rooms`, `tasks`, and `guest_requests` to return hotel KPIs and 20 floor summaries.
2. `GET /api/v1/rooms/board` filters rooms in SQL and loads only lightweight column projections (`RoomTileOut`) via 3 bulk `IN (...)` queries—omitting full task history and request text until a user opens `RoomDetailSheet` (`GET /api/v1/rooms/{id}`).
3. `GET /api/v1/rooms/list`, `GET /api/v1/tasks`, and `GET /api/v1/guest-requests` execute SQL filtering, sorting, and `LIMIT`/`OFFSET` pagination *before* hydrating cleaner names and active stay notes for the current page.

## Deterministic task priority rules

`GET /api/v1/tasks` evaluates priority in PostgreSQL using hotel-local day boundaries (`Europe/London`) and the active clock (`now_utc` or simulated `?at=`):
1. **Rank 1 (`urgent`):** Pending `dirty` turnover with `next_arrival_at <= now_utc`, or any pending task with `due_at <= now_utc`.
2. **Rank 2 (`urgent`):** Pending `dirty` turnover or explicit `due_at` due within 60 minutes.
3. **Rank 3 (`high`):** Pending guest service requests (`amenity_delivery`, `other_housekeeping`).
4. **Rank 4 (`high`):** Pending turnover on a room arriving later today in hotel-local calendar time.
5. **Rank 5 (`normal`):** Routine `stayover_cleaning` and turnovers with scheduled future arrivals.
6. **Rank 6 (`low`):** Unscheduled pending turnovers (`next_arrival_at IS NULL`).
7. **Rank 7 (`low`):** Completed or cancelled tasks.

Within each rank, tasks sort by effective deadline (`next_arrival_at` for turnovers, `due_at` when explicitly set for service tasks—never invented when `NULL`), then `created_at ASC`, `floor ASC`, `room.number ASC`.

## Bulk assignment concurrency

`PATCH /api/v1/tasks/bulk-assignment` accepts up to 100 deduplicated `task_ids` and an optional `cleaner_id`:
- Checks cleaner existence (`404 CLEANER_NOT_FOUND`) and task existence (`404 TASK_NOT_FOUND`).
- Locks distinct parent `Room` rows sorted by `Room.id`, then locks `Task` rows sorted by `Task.id` (`SELECT ... FOR UPDATE`), eliminating deadlock cycles across overlapping concurrent bulk requests.
- Rejects the entire batch with `409 TASK_NOT_PENDING` if any selected task is already completed or cancelled (atomic rollback; no partial updates).

## Guest requests, AI grounding, and hotel time

- `submit_guest_request` persists `GuestRequest(status='received')` in TX1, runs Cloudflare Workers AI outside open DB transactions (25s deadline), validates and grounds every quote via `validate_and_normalize_extraction()`, and rechecks the stay in TX2 before saving tasks/notes.
- Active `GuestNote` entries (`skip_cleaning`, `preference`, `general`) are stay-scoped (`Room.status == 'occupied'` and `Room.current_stay_id == GuestNote.stay_id`) and respect `valid_until > now_utc`. Same-day `skip_cleaning` notes expire at hotel-local midnight and surface prominently in both `RoomDetailSheet` and `TasksPage` before staff act on cleaning tasks.
- A shared React `HotelClockProvider` propagates live server-anchored time and optional simulated `Demo Time` (`?at=`) across Rooms, Tasks, and Staff without mutating database timestamps or triggering automatic status transitions.

## Migrations and idempotent seeding

- `0004_scale_200_rooms` adds `rooms.floor`, `tasks.estimated_minutes`, `tasks.due_at`, and composite indexes while backfilling existing rooms safely in place.
- `app.seed.seed_if_empty()` inserts only missing cleaners (from the 16-cleaner roster) and missing rooms (`101–110` .. `2001–2010`), preserving existing rooms, stays, tasks, notes, and requests during upgrades.
