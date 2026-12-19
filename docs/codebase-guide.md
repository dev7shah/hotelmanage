# Butler codebase guide

The application runs on React and Vite, FastAPI, and PostgreSQL. Start the local API with `python -m app.dev` from `backend/`. Render starts `app.main:app`. The local launcher binds to loopback and the hosted app requires the reviewer credential.

| Path | What lives there |
| --- | --- |
| `frontend/src/App.tsx` | Reviewer entry, shared `HotelClockProvider`, and routes for Rooms, Tasks, Staff, Guest Requests, and Guest demo |
| `frontend/src/components/AppShell.tsx` | Desktop sidebar, utility clock/sync bar, and mobile bottom navigation |
| `frontend/src/pages/` and `features/` | `RoomsPage` (`RoomFloorMap`, `RoomListTable`, `RoomDetailSheet`), `TasksPage`, `StaffPage`, `GuestRequestsPage`, `GuestPage` |
| `frontend/src/lib/` | Typed API client (`api.ts`), shared query keys (`queries.ts`), `clock-context.tsx`, and `hotel-time.ts` |
| `backend/app/api/` | FastAPI routes, access checks, dependency injection, and response schemas |
| `backend/app/services/` | Room overview/board/list hydration, priority task queue, bulk assignment, workload, booking reconciliation, and reset |
| `backend/app/ai/` | Cloudflare adapter, extraction schema, and grounding |
| `backend/app/models.py` and `backend/alembic/` | SQLAlchemy models, constraints, indexes, and migration history (`0001`–`0004`) |
| `backend/tests/` and `frontend/tests/` | PostgreSQL regressions with mocked inference, plus frontend unit tests |

## Common flows

- **Checkout & turnover:** `RoomDetailSheet` sends `POST /api/v1/rooms/{id}/checkout`. `checkout_room` locks the room, checks `stay_id`, cancels open stay tasks, and inserts one pending `turnover_cleaning` task. Completing it via `complete_task` moves the room to `ready`; completing service tasks keeps the room `occupied`.
- **Priority queue & bulk assignment:** `GET /api/v1/tasks` ranks work across 5 SQL priority tiers using hotel-local time (`Europe/London`) or simulated `?at=`. `PATCH /api/v1/tasks/bulk-assignment` locks rooms then tasks in ID order and fails atomically if any task is no longer pending.
- **Guest request:** `GuestPage` saves a draft with `external_message_id`. `submit_guest_request` persists first (TX1), runs Cloudflare AI outside transactions, grounds quotes, and rechecks stay state (TX2).
