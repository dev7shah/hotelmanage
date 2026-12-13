# Butler AI Housekeeping Board — Architecture & Implementation Specification

> Primary product scope: [docs/research.md](research.md).  
> Designed as a calm, mobile-first modular monolith sized for a 4–6 hour engineering exercise.

---

## 1. Architectural Principles & Scope Boundaries

- **Modular Monolith:** One React/Vite SPA, one Python/FastAPI backend, one PostgreSQL database, and one structured-output LLM provider (`google-genai`).
- **Single Source of Truth:** FastAPI + PostgreSQL enforce every room transition, task invariant, stay boundary, and AI extraction outcome. The frontend never derives authoritative room state locally.
- **Keep Out:** No Redis, Kafka, Celery, microservices, vector databases, RAG, LangChain, autonomous agents, authentication/SSO, or dashboard analytics bloat.
- **Explicit Deviations from Initial Draft:**
  - *LLM provider:* `AI_PROVIDER` selects one provider for the backend and live eval. Gemini uses `gemini-3.5-flash-lite` by default. Set `AI_PROVIDER=groq` and `GROQ_API_KEY` to use Groq's `openai/gpt-oss-20b`. Both providers implement the same extraction interface.
  - *No extra `activity_logs` or `/rooms/{id}/mark-cleaned` endpoints:* Operational continuity across cleaner reassignments uses `tasks`, `guest_requests`, `guest_notes`, and `booking_events`; completing a room's active `turnover_cleaning` task uses the canonical `POST /api/v1/tasks/{task_id}/complete` route.
  - *Hosting (`Vercel` + `Render Free Web` + `Neon Free Postgres`):* Render free PostgreSQL deletes databases after 30 days and Supabase pauses after 7 idle days; Neon persists across deployments and auto-wakes in ~400ms, meeting the 2+ week availability target without paid upgrades.

---

## 2. High-Level Architecture

```text
   Staff Board & Review Inbox              Guest Messaging View
               \                                    /
                React + TypeScript + Vite (Vercel)
                                 |
               TanStack Query (Server State & Retries)
                                 |
                       HTTPS / REST (/api/v1)
                                 |
                    FastAPI + Uvicorn (Render)
                                 |
                        Pydantic Validation
                                 |
            Domain Services (Synchronous SQLAlchemy 2.x)
           +-----------+-----------+-----------+----------+
         Rooms       Tasks     Requests     Events     Demo
           +-----------+-----------+-----------+----------+
                                 |
                       PostgreSQL (Neon / Docker)

   AI Pipeline (Non-Blocking Transaction Split):
   TX1 (Persist & Commit) -> Bounded Gemini Call (10s, no DB locks) -> TX2 (Revalidate stay & apply/review)
```

---

## 3. Database Design & ER Diagram

All timestamps are stored as timezone-aware UTC (`TIMESTAMPTZ`). Hotel-local day boundaries (`"today"` notes, arrival priority) use configurable `HOTEL_TIMEZONE` (default `America/New_York`).

```mermaid
erDiagram
    CLEANERS ||--o{ TASKS : assigned_to
    ROOMS ||--o{ TASKS : has
    ROOMS ||--o{ GUEST_REQUESTS : receives
    ROOMS ||--o{ GUEST_NOTES : carries
    ROOMS ||--o{ BOOKING_EVENTS : logs
    GUEST_REQUESTS ||--o{ TASKS : originates
    GUEST_REQUESTS ||--o{ GUEST_NOTES : originates

    ROOMS {
        int id PK
        varchar number UK
        varchar room_type
        varchar status
        varchar current_stay_id
        timestamptz next_arrival_at
        timestamptz last_booking_event_at
        varchar last_booking_event_id
        timestamptz created_at
        timestamptz updated_at
    }

    CLEANERS {
        int id PK
        varchar name
    }

    TASKS {
        int id PK
        int room_id FK
        varchar stay_id
        int assigned_cleaner_id FK
        int source_request_id FK
        varchar type
        varchar description
        int quantity
        varchar status
        timestamptz created_at
        timestamptz completed_at
    }

    GUEST_REQUESTS {
        int id PK
        int room_id FK
        varchar stay_id
        varchar channel
        varchar external_message_id
        text original_message
        varchar status
        text review_reason
        jsonb extracted_payload
        text failure_reason
        text resolution_note
        timestamptz created_at
        timestamptz processed_at
        timestamptz reviewed_at
    }

    GUEST_NOTES {
        int id PK
        int room_id FK
        varchar stay_id
        int source_request_id FK
        varchar type
        text content
        timestamptz valid_until
        timestamptz created_at
    }

    BOOKING_EVENTS {
        varchar event_id PK
        int room_id FK
        varchar type
        timestamptz occurred_at
        timestamptz received_at
        varchar processing_result
    }
```

### Entities & Constraints
- **`rooms` (10 seeded rooms `101`–`110`):** `status IN ('occupied', 'dirty', 'ready')`, nullable `current_stay_id` (UUID string generated for active stays; `NULL` when `dirty`/`ready`), `next_arrival_at`, and stretch-goal `last_booking_event_at` / `last_booking_event_id`.
- **`cleaners` (4 seeded attendants):** `id`, `name`.
- **`tasks`:**
  - `type IN ('turnover_cleaning', 'stayover_cleaning', 'amenity_delivery', 'other_housekeeping')`
  - `status IN ('pending', 'completed', 'cancelled')`
  - `quantity`: `CHECK (quantity IS NULL OR (quantity >= 1 AND quantity <= 50))` *(allows staff-reviewed quantities up to 50; AI auto-application enforces `1..10`, routing `11..50` to human review).*
  - **Partial Unique Index:** `CREATE UNIQUE INDEX uq_room_one_pending_turnover ON tasks (room_id) WHERE type = 'turnover_cleaning' AND status = 'pending';`
  - **Cleaner Assignment Model:** Assigning a cleaner to a dirty room assigns its single active `turnover_cleaning` task (`tasks.assigned_cleaner_id`). No duplicate column on `rooms`.
- **`guest_requests`:**
  - `status IN ('received', 'processed', 'needs_review', 'resolved')`
  - **Partial Unique Index:** `CREATE UNIQUE INDEX uq_guest_req_channel_ext_id ON guest_requests (channel, external_message_id) WHERE external_message_id IS NOT NULL;`
  - Preserves `original_message`, candidate `extracted_payload` (including supporting excerpts), sanitized `failure_reason`, and `resolution_note` permanently across checkouts.
- **`guest_notes`:**
  - `type IN ('skip_cleaning', 'preference', 'general')`
  - Active note filter: `room.status == 'occupied' AND guest_notes.stay_id == room.current_stay_id AND (valid_until IS NULL OR valid_until > NOW())`. Prior-stay notes remain in DB for history and stop appearing immediately upon checkout.
- **`booking_events` (stretch goal):**
  - `event_id` (`PK`), `type IN ('checkin', 'checkout')`, `processing_result IN ('applied', 'ignored_stale', 'ignored_redundant')`.

---

## 4. State Machines, Consistency & Concurrency

### Room, Task & Request Lifecycles

```mermaid
stateDiagram-v2
    [*] --> occupied: Seed or PMS checkin
    occupied --> dirty: Checkout ("+1 turnover_cleaning task")
    dirty --> ready: Complete turnover_cleaning task
    ready --> occupied: PMS checkin ("stretch goal")
```

```mermaid
stateDiagram-v2
    state "Task Status" as Task {
        [*] --> pending
        pending --> completed: Staff confirms completion
        pending --> cancelled: Checkout cancels stay tasks / Checkin cancels stale turnover
    }
    state "Guest Request Status" as Req {
        [*] --> received: TX1 committed before LLM call
        received --> processed: TX2 grounded & valid
        received --> needs_review: Ambiguous / ungrounded / stay changed / LLM failure
        needs_review --> resolved: Staff approves or dismisses
        received --> resolved: Staff recovers stale interrupted request
    }
```

### Consistency Model: DB Constraints vs. Transactional Logic
Operational mutations lock the room first, then the tasks, guest requests or notes they need. Demo reset takes an exclusive transaction-level advisory lock before locking all rooms by ID. Booking updates take the shared form of that lock before reading event IDs or locking a room. This lets updates for separate rooms proceed concurrently and keeps reset from deleting an event while it is being reconciled.

| Invariant / Race Scenario | Enforcement Layer | Exact Behavior |
| :--- | :--- | :--- |
| Max 1 pending `turnover_cleaning` per room | **PostgreSQL Partial Unique Index** (`uq_room_one_pending_turnover`) + `rooms FOR UPDATE` | Physically impossible to insert two open turnover tasks even under parallel requests. |
| Simultaneous checkout requests | **Application Transaction** (`rooms FOR UPDATE`) | First sets `dirty` + 1 turnover task (`200`); second sees `status != 'occupied'` and returns **`409 Conflict`**. |
| Checkout during LLM processing | **Two-Transaction Split** (`TX1` commit -> LLM -> `TX2` locks `rooms` & `guest_requests`) | `TX2` sees `room.current_stay_id != req.stay_id`; routes request to `needs_review` with no tasks/notes created. |
| Checkout during human review | **Application Transaction** (`resolve` locks `rooms` & `guest_requests`) | If `room.current_stay_id != req.stay_id`, creating stay tasks/notes returns `409 Conflict`; dismissing/resolving without tasks is permitted. |
| Human resolution racing LLM response | **Application Transaction** (`guest_requests FOR UPDATE`) | If staff resolves while LLM is in flight, `TX2` sees `status != 'received'` and exits without overwriting or duplicating tasks. |
| Completing stale/cancelled cleaning task | **Application Transaction** (`rooms` + `tasks FOR UPDATE`) | Requires `task.status == 'pending'` AND (`task.type != 'turnover_cleaning'` OR `room.status == 'dirty'`); returns `409` otherwise. |
| Demo reset during LLM processing | **Application Transaction** (`pg_advisory_xact_lock` + all `rooms` locked by `id`) | Reset serializes concurrent resets cleanly, deletes active requests, and regenerates `stay_id`s; `TX2` detects missing rows and returns **`409 DEMO_RESET_CONFLICT`**. |
| Expired notes & prior-stay service tasks | **Checkout Transaction + Query Filter** | Checkout cancels pending non-turnover tasks and clears `room.current_stay_id`; expired notes (`valid_until <= now`) and old `stay_id` notes never render on active rooms. |
| Duplicate client submission & payload reuse | **DB Unique Index** (`uq_guest_req_channel_ext_id`) + App check | Same `external_message_id` + same `(room_id, original_message)` returns `200 OK`; different payload with same key returns **`409 IDEMPOTENCY_CONFLICT`**. |

---

## 5. REST API Contracts (`/api/v1`)

| Method | Path | Purpose | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Readiness probe (`SELECT 1`) | `200` / `503` |
| `GET` | `/api/v1/rooms` | Board rooms (optional `?status=`) with active turnover task, pending tasks, active notes, unresolved request count | `200` |
| `GET` | `/api/v1/rooms/{room_id}` | Full room detail, tasks, active notes, and room guest requests | `200` / `404` |
| `POST` | `/api/v1/rooms/{room_id}/checkout` | `occupied -> dirty`, cancel prior stay tasks, create 1 turnover task | `200` / `404` / `409` |
| `GET` | `/api/v1/cleaners` | List seeded cleaners | `200` |
| `PATCH` | `/api/v1/tasks/{task_id}/assignment` | Assign/reassign/unassign `cleaner_id` on a pending task | `200` / `404` / `409` / `422` |
| `POST` | `/api/v1/tasks/{task_id}/complete` | Complete task; moves `dirty -> ready` iff `turnover_cleaning` | `200` / `404` / `409` |
| `POST` | `/api/v1/guest-requests` | Rate-limited persist-first extraction (`room_id`, `message`, optional `external_message_id`) | `201` / `200` / `404` / `409` / `422` / `429` |
| `GET` | `/api/v1/guest-requests` | List requests (`?status=needs_review\|received\|processed\|resolved` or `attention`) | `200` |
| `GET` | `/api/v1/guest-requests/{request_id}` | Single request with linked tasks/notes | `200` / `404` |
| `POST` | `/api/v1/guest-requests/{request_id}/resolve` | Staff approve edited tasks/notes or dismiss (`409` if stay no longer active when adding tasks) | `200` / `404` / `409` / `422` |
| `POST` | `/api/v1/demo/reset` | Explicitly confirmed demo reset restoring 10 rooms, 4 cleaners, initial tasks (never auto-run on startup) | `200` / `422` |
| `POST` | `/api/v1/booking-events` | Stretch: deduplicated, timestamp-ordered PMS event webhook | `200` / `404` / `409` / `422` |

- **Error Envelope:** `{"detail": "...", "code": "ERROR_CODE"}`.

---

## 6. AI Extraction & Human Review Pipeline

- **Model & Structured Output:** Gemini and Groq use the same Pydantic extraction schema and one provider request with a default 10-second timeout. The backend then checks the result against the guest's message.
  - `tasks`: `type` in `('amenity_delivery', 'stayover_cleaning', 'other_housekeeping')` (*`turnover_cleaning` excluded*), `description: str`, `quantity: int | None` (`null` when unstated), `source_excerpt: str`.
  - `notes`: `type` in `('skip_cleaning', 'preference', 'general')`, `content: str`, `duration: Literal['today', 'stay'] | None`, `source_excerpt: str`.
  - `unhandled_clauses: list[str]`, `needs_review: bool`, `review_reason: str | None`.
- **Semantic & Grounding Validation:**
  1. Every extracted item's `source_excerpt` must match a word-bounded normalized substring of `original_message`, with token-subset item grounding (supporting natural paraphrasing and pluralization) and clause-scoped negation checks.
  2. Auto-applied `quantity` must be `None` or `1..10` parsed from explicit numeric or multilingual word counts in `source_excerpt` (`11..50` escalates to `needs_review`; `<= 0` or `> 50` fails validation; ranges/multi-item conjunctions escalate).
  3. Contradictory combinations (e.g. `skip_cleaning` + `stayover_cleaning`), empty extractions, non-empty `unhandled_clauses`, or partial ambiguity/unsupported/prompt-injection content route the **entire** request to `needs_review` while preserving helpful model-supplied reasons (never partial auto-creation).
  4. `duration == 'today'` resolves `valid_until` deterministically from `guest_request.created_at` in `HOTEL_TIMEZONE` (end of that local day in UTC).
- **Review Inbox Clarity:**
  - `status == 'received'` with age `< 30s` renders as `"Processing..."` (not as an error); age `>= 30s` surfaces in the Review Queue as `"Processing interrupted — needs review"`.
  - Requests whose `stay_id != room.current_stay_id` show a clear **`Guest checked out`** badge so staff dismiss rather than creating tasks for a departed guest.

---

## 7. Stretch Goals: Booking-Event Reconciliation & Arrival Priority

- **Booking Event Rules (`POST /api/v1/booking-events`):**
  1. **Event ID Deduplication:** `booking_events.event_id` is `PRIMARY KEY`. If `event_id` already exists:
     - Identical `(type, room_id, occurred_at)` -> return `200 OK` (`outcome: "duplicate"`).
     - Conflicting payload for same `event_id` -> return **`409 EVENT_ID_CONFLICT`**.
  2. **Ordering & Tie-Breaking:** Under `rooms FOR UPDATE`, compare `(event.occurred_at, event.event_id)` against `(room.last_booking_event_at, room.last_booking_event_id)`:
     - A lower ordering key records `processing_result = 'ignored_stale'` and leaves the room and tasks untouched. At equal timestamps, the lexicographically greater event ID wins.
     - Newer `checkin` -> set `occupied`, generate fresh `current_stay_id`, cancel any pending `turnover_cleaning` or stale stay tasks, update `last_booking_event_*`.
     - Newer `checkout`:
       - If `room.status == 'occupied'` -> run normal checkout (`dirty` + 1 turnover task), update `last_booking_event_*` (`applied`).
       - If `room.status == 'dirty'` -> update `last_booking_event_*`, keep existing single turnover task (`applied`).
       - If `room.status == 'ready'` -> room was already cleaned after an earlier checkout without a new check-in; **do not reopen to `dirty`**, update `last_booking_event_*`, record `processing_result = 'ignored_redundant'`.
- **Documented Limitations:** Simplified current-state reconciliation per room (LWW on `occurred_at`, `event_id` tie-breaker), not full historical event sourcing. Manual UI checkouts do not fabricate PMS timestamps, so historical PMS replays older than unrecorded manual activity assume PMS timestamps govern booking-stream ordering.
- **Arrival Priority:** The API uses `HOTEL_TIMEZONE` to calculate `is_arriving_today` and `arrival_label`. Within each status group, today's arrivals come first, then future arrivals, then rooms without a current arrival. Arrival time and room number break ties. Demo reset seeds arrivals relative to the current hotel date.

---

## 8. Security, Deployment & Evaluation

- **Public Demo Hardening & Trusted Proxy Assumptions:** All secrets server-side; strict `ALLOWED_ORIGINS` CORS; `1..1000` char message bound; bounded single-attempt `10s` LLM timeout; in-memory sliding-window per-IP rate limiter (`RATE_LIMIT_PER_MINUTE` -> `429`, skipped on idempotent retries, and **never** reset by `/api/v1/demo/reset`) + daily LLM call cap (`AI_DAILY_LIMIT`, routing excess new submissions safely to `needs_review` so messages are never dropped). Direct peers never honor `X-Forwarded-For` (`TRUST_PROXY_HEADERS=false` by default); when hosted behind a managed reverse proxy such as Render (`TRUST_PROXY_HEADERS=true`), forwarding headers are accepted only from configured `TRUSTED_PROXY_CIDRS` and parsed right-to-left (stopping at the first untrusted client IP) so spoofed leftmost headers cannot bypass rate limiting. Single-process in-memory limiter resets on container restart and does not share counters across horizontally scaled replicas.
- **Hosting Cold-Start UX:** Frontend detects slow initial API response (`> 3s`) or transient `502`/`503` on Render wakeup and shows a calm `"Waking housekeeping server..."` retry state rather than failing abruptly.
- **Testing & AI Evaluation:**
  - Deterministic Pytest + HTTPX tests against **PostgreSQL** (`compose.yaml`) with mocked LLM covering all core invariants, concurrency races, stale-stay checks, and stretch booking-event edge cases.
  - Separate `tests/eval_dataset.json` + manual evaluation script (`scripts/eval_ai.py`) verifying real Gemini structured extraction across all 10 required prompt categories (single-intent, multi-intent, unspecified qty, explicit qty, temporary cleaning preference, ambiguous, contradictory, unsupported, multilingual, prompt injection).

---

## 9. Repository Structure & Prioritized Build Order

```text
butler/
├── docs/
│   ├── research.md
│   └── architecture.md
├── backend/
│   ├── app/
│   │   ├── api/            # health.py, rooms.py, cleaners.py, tasks.py, requests.py, demo.py, events.py
│   │   ├── ai/             # extractor.py, prompts.py
│   │   ├── services/       # rooms.py, tasks.py, requests.py, demo.py, events.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── rate_limit.py
│   │   ├── seed.py
│   │   └── main.py
│   ├── alembic/
│   ├── scripts/eval_ai.py
│   ├── tests/
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── components/ui/
│   │   ├── features/       # rooms/, inbox/, guest/
│   │   ├── pages/          # BoardPage.tsx, InboxPage.tsx, GuestPage.tsx
│   │   ├── lib/            # api.ts, query-client.ts
│   │   ├── types/          # api.ts
│   │   └── App.tsx
│   ├── package.json
│   └── .env.example
├── compose.yaml
├── .gitignore
└── README.md
```

### Strict Execution Order
1. **Phase 1 — Foundation, Models, Migrations & Seed** *(starting now)*
2. **Phase 2 — Core Room Lifecycle & Task Assignment API**
3. **Phase 3 — Real Gemini Extraction & Human Review API**
4. **Phase 4 — Mobile-First Frontend (`Board`, `Inbox`, `Guest`, `Demo Reset`)**
5. **Phase 5 — PostgreSQL Pytest Suite & Live Model Evaluation**
6. **Phase 6 — Public Deployment (Neon + Render + Vercel) & End-to-End Verification**
7. **Phase 7 — Stretch Goals (`booking_events` & `arrival priority`) + Stretch Tests**
