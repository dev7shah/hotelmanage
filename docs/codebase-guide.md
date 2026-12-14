# Butler codebase guide

The demo runs on React and Vite, FastAPI, and PostgreSQL. Start the local API with `python -m app.dev` from `backend/`. Render starts `app.main:app`. The local launcher binds to loopback and the hosted app requires the reviewer credential.

| Path | What lives there |
| --- | --- |
| `frontend/src/App.tsx` | Reviewer entry and Board, Inbox, and Guest routes |
| `frontend/src/pages/` and `features/` | Room filters, room sheets, task controls, guest submission, and review |
| `frontend/src/lib/` | Typed API calls, query client, reviewer link, and hotel clock |
| `backend/app/api/` | FastAPI routes, access checks, dependency injection, and response schemas |
| `backend/app/services/` | Room and task state changes, booking order, guest request processing, and reset |
| `backend/app/ai/` | Cloudflare adapter, extraction schema, and grounding |
| `backend/app/models.py` and `backend/alembic/` | SQLAlchemy models, constraints, and schema migration history |
| `backend/tests/` and `frontend/tests/` | PostgreSQL regressions with mocked inference, plus frontend unit tests |

## Follow an action

**Checkout.** `RoomDetailSheet` sends the room and stay IDs through `lib/api.ts`. FastAPI validates the input and supplies a database session. `checkout_room` locks the room, checks the stay, and creates its turnover task in the same transaction that marks the room Dirty. `complete_task` locks the room before the task. A completed turnover makes the room Ready. Service tasks leave room status as it was. The frontend invalidates the affected queries after a successful mutation.

**Booking update.** `reconcile_booking_event` takes the shared reset lock and the room lock. The event ID makes retries idempotent. The timestamp and event ID determine which event takes precedence. Demo reset takes the exclusive reset lock before reseeding.

**Guest request.** The form retains a submission ID for retries. `submit_guest_request` saves the original message, runs extraction outside the transaction, then rechecks the stay before applying results. Failed or unclear requests appear in the Inbox. `resolve_guest_request` applies staff edits or a dismissal in a transaction. The guest receives a processing status while the reviewer can inspect the original request and candidates.

## Database relationships

A room has tasks, notes, and guest requests. Stay IDs tie them to the guest occupancy that generated them. A task can reference a cleaner and its originating guest request. The partial unique index permits one pending turnover per room. Booking events reference rooms and are keyed by external event ID.

## Common changes

- **Policy hours or timezone:** Update the backend environment settings. The board reads these values from API headers. The browser clock updates labels locally, and queries refresh server data separately.
- **Room or cleaner demo data:** Update `backend/app/seed.py`. Use demo reset on a disposable database to verify the new seed.
- **Task labels or filters:** Start at `RoomCard.tsx` or `RoomDetailSheet.tsx`. If you change a response contract, update the Pydantic schema and `frontend/src/types/api.ts` together.
- **Database constraints:** Add an Alembic revision. Exercise it on an empty PostgreSQL database and rerun the regression suite described in the README.
