# Butler Housekeeping Operations Platform

A hospitality housekeeping operations platform built for a **200-room hotel (20 floors, 10 rooms per floor)** with room-centric floor management, a unified task-centric queue, bulk cleaner assignment, staff workload balancing, simulated hotel-clock controls, and AI-assisted guest request extraction.

## Workflows

- **Rooms (`/staff/rooms`)** shows one floor at a time. Use Overdue prep, Arriving today or Dirty to filter the hotel, or switch to the paginated list. Type an exact room number and press Enter to open its details for checkout, cleaner assignment or task completion.
- **Tasks (`/staff/tasks`)** groups work into All pending, Urgent, Unassigned and My Work. Staff can see deadlines and guest instructions, assign or complete individual tasks, or select pending tasks on the current page to assign them together.
- **Staff (`/staff/staff`):** Cleaner workload view across 16 housekeeping attendants showing actual pending turnover/service counts, urgent tasks, assigned floors, today's completions, and a drill-down task drawer.
- **Guest Requests (`/staff/requests`) & Guest Demo (`/guest`):** Typed guest requests routed through Cloudflare Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`) with deterministic grounding checks and human-in-the-loop Inbox review.

## Run locally

Use Docker Compose, Python 3.12+, `uv`, and Node.js 22.12+. From the repository root:

```sh
docker compose up -d --wait postgres
cd backend
cp -n .env.example .env
uv sync --locked
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.seed

export DEMO_RESET_ENABLED=true
uv run --no-sync python -m app.dev
```

In a second terminal from the repository root:

```sh
cd frontend
cp -n .env.example .env
npm ci
npm run dev
```

Open `http://127.0.0.1:5173/`. The local launcher binds to loopback, requires a local database, and permits keyless local Vite requests while keeping the standard `app.main:app` entry point locked behind `REVIEWER_KEY` and `BOOKING_EVENT_KEY`.

On the hosted demo, open the reviewer link (`https://your-demo.example/#review=YOUR_REVIEWER_KEY`). The frontend reads the fragment, stores it in tab-scoped `sessionStorage`, and sends it in the `Authorization: Bearer` header.

## Database migrations, expansion, and seeding

- **Schema migrations (`backend/alembic/`):** `0004_scale_200_rooms` adds `rooms.floor`, `tasks.estimated_minutes`, `tasks.due_at`, and composite indexes for floor, status, type, assignment, and completion queries. Existing rows are backfilled in place (`floor` derived from room number) without deleting data.
- **Idempotent seeding (`backend/app/seed.py`):** Running `uv run --no-sync python -m app.seed` inserts only missing cleaners (up to 16) and missing rooms (`101–110` .. `2001–2010`), preserving existing rooms, stays, tasks, notes, and requests on upgraded databases. Running it repeatedly is a no-op.
- **Demo reset:** `POST /api/v1/demo/reset` works only when `DEMO_RESET_ENABLED=true` and restores the 200-room fictional dataset cleanly under an exclusive Postgres advisory lock.

## Architecture highlights

- **Hotel-wide overview & lightweight map:** `GET /api/v1/rooms/overview` runs aggregate SQL counts across all 200 rooms and 20 floors; `GET /api/v1/rooms/board` returns compact tile summaries in constant bulk queries (avoiding N+1 fetches and omitting full task history until a room is opened).
- **Server-side pagination & sorting:** `GET /api/v1/rooms/list`, `GET /api/v1/tasks`, and `GET /api/v1/guest-requests` apply SQL filtering, priority ranking, and `LIMIT`/`OFFSET` pagination before hydrating related entities.
- **Deterministic task priority rules:** Pending tasks sort in 5 SQL-evaluated priority ranks aligned with `Europe/London` hotel time (and optional simulated `?at=` timestamp):
  1. Overdue room prep (`dirty` turnover past `next_arrival_at`) or overdue `due_at` (`urgent`)
  2. Dirty room check-in or `due_at` within 60 minutes (`urgent`)
  3. Pending guest service requests (`amenity_delivery`, `other_housekeeping`) (`high`)
  4. Dirty rooms arriving later today (`high`)
  5. Routine `stayover_cleaning` and future/unscheduled turnovers (`normal`/`low`)
  Service tasks without an explicit `due_at` never invent an arrival deadline.
- **Bulk cleaner assignment:** `PATCH /api/v1/tasks/bulk-assignment` validates cleaner and task IDs, locks affected `rooms` then `tasks` in ascending ID order to prevent deadlocks, rejects non-pending tasks atomically (`409 Conflict` with full rollback), and commits cleanly.

## Cloudflare Workers AI

Set these in `backend/.env` locally or Render's environment for live AI extraction:

```dotenv
CLOUDFLARE_ACCOUNT_ID=your-account-id
CLOUDFLARE_API_TOKEN=your-workers-ai-token
CLOUDFLARE_MODEL=@cf/meta/llama-3.3-70b-instruct-fp8-fast
```

Verify a single mixed request with:

```sh
cd backend
uv run --no-sync python -m scripts.eval_ai --case required_mixed_request
```

The backend saves the guest message in transaction 1, calls Cloudflare outside open database locks (25s deadline), validates and grounds every task/note quote against the message, and rechecks the stay in transaction 2. Unclear requests, high quantities (`>10`), or provider errors stay in the Guest Requests Inbox for staff resolution.

## Verify

```sh
# From backend/
uv run --no-sync pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .

# From frontend/
npm test
npx --no-install tsc -b
npm run build
```

## Deploy (Neon + Render + Vercel)

1. Provision Neon PostgreSQL (`DATABASE_URL` with TLS). **Do not reset a populated production database automatically**; the Render build runs `alembic upgrade head` and idempotent `python -m app.seed`, which preserves existing rows while expanding schema/missing rooms safely.
2. Deploy the backend via [`render.yaml`](render.yaml) (generates `REVIEWER_KEY` and `BOOKING_EVENT_KEY`, verifies `/health`).
3. Deploy the frontend on Vercel (`frontend` root, Vite preset, `dist` output, `VITE_API_URL` pointing to the Render HTTPS origin, and `ALLOWED_ORIGINS` set on Render to match Vercel).

See [architecture](docs/architecture.md) and [codebase guide](docs/codebase-guide.md) for implementation details.
