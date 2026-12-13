# Butler Housekeeping Board

A staff housekeeping board and review inbox, plus a separate in-room guest portal. Both use the same FastAPI service and PostgreSQL database.

## Run locally

You need Docker Compose, Python 3.12+, uv, and Node.js 22.12+.

```sh
docker compose up -d --wait postgres
cd backend
cp -n .env.example .env
uv sync --locked
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.seed
uv run --no-sync uvicorn app.main:app --reload
```

In a separate terminal from the repo root:

```sh
cd frontend
cp -n .env.example .env
npm ci
npm run dev
```

Open the [staff board](http://127.0.0.1:5173/staff), [staff inbox](http://127.0.0.1:5173/staff/inbox), [demo entry](http://127.0.0.1:5173/demo), or [API docs](http://127.0.0.1:8000/docs). The seed command fills an empty database. The **Reset demo** button replaces the shared fictional board after confirmation.

The inbox labels seeded requests **Demo example**. Guest submissions without a working provider preserve the original message and go to staff review. Provider keys belong in the backend environment.

## Guest portal

Set a random backend `GUEST_SESSION_SECRET` of at least 32 characters. For local evaluation, set `GUEST_DEMO_ENABLED=true` in the backend and open [Guest portal demo](http://127.0.0.1:5173/guest?demo=1). It opens the fictional stay in `GUEST_DEMO_ROOM`, 101 by default. Reset the fictional board if that guest has checked out. The Render demo blueprint generates its own signing secret.

For a local demo run, start the backend with both values set:

```sh
GUEST_SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  GUEST_DEMO_ENABLED=true uv run --no-sync uvicorn app.main:app --reload
```

For a tablet assigned to an active room, issue a fresh private link from `backend/` and open it on the device:

```sh
uv run --no-sync python -m app.guest_link 101 --origin https://your-frontend.example
```

The link is tied to the current stay and expires after seven days or when the stay ends. Clear the tablet session and issue a new link upon reassignment. The browser removes the token from the address after pairing and keeps it in that tab's session storage. Use HTTPS and handle links as bearer credentials.

Quick actions use the same task and preference records as staff review. Guest receipts report task completion from stored task state. A note-only request is shown as a saved preference. A custom message can be received while it is still waiting for housekeeping to review it. The portal displays recent requests for the active stay without staff assignments or review details.

The legacy web submission route is disabled by default and can be enabled explicitly for backwards compatibility. Before using real guest data, keep it disabled, set `GUEST_DEMO_ENABLED=false`, and protect staff pages and operational API routes behind staff access controls. The take-home's staff dashboard and reset operation are public by design. The guest link protects only the guest API. Individual room links remain usable by anyone who holds them until expiry or the end of the stay.

## Optional WhatsApp Cloud API

The adapter is disabled by default and the demo needs no Meta account. Live setup requires a Meta app and WhatsApp Business phone number, a Graph API version supported by that app, and the backend variables in [backend/.env.example](backend/.env.example). Subscribe the app to message webhooks at `/api/v1/whatsapp/webhook`. It validates the subscription challenge, checks the raw-body signature and target phone number ID, and uses Meta message IDs for deduplication.

Provide `WHATSAPP_STAY_BINDINGS` as a private JSON mapping from verified WhatsApp sender numbers in digits-only international format to `{"stay_id":"…","verified_at":"…"}`. Source both values from a trusted front-desk pairing for the current stay. The adapter rejects associations when that stay ends or when the message predates the binding. Unknown numbers receive a generic front-desk reply. There is no phone-based room guessing.

Guests can send **MENU** for service options or **STATUS** to receive actual fulfillment updates. Menu amenities default to one item. Free-text requests use the same AI and human-review path as the tablet. Replies are limited to the customer service window following a guest message. Proactive notifications and template registration are deferred. Staff can still see every task and request in the shared dashboard.

Live activation requires a public HTTPS endpoint and a verified smoke test with the Meta app's test recipient. Delivery claims prevent routine duplicate replies on repeated webhooks. An API process crash during delivery can lose an acknowledgment, and a network failure after Meta accepts an outbound message can produce a duplicate acknowledgment on retry. The guest request stays recorded in either case. Treat the phone mapping and credentials as production secrets.

## Verify

```sh
# From backend/
uv run --no-sync pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .

# From frontend/
npm test
npm exec -- tsc --noEmit
npm run build
```

The PostgreSQL tests apply migrations to `TEST_DATABASE_URL` and reset its fixtures. Compose creates a separate `butler_test` database when its volume is first initialized. If you reuse a volume without it, create it with `docker compose exec postgres createdb -U butler butler_test`. The tests use stubbed extractors and require no AI credentials.

### Butler's booking sample

From a freshly reset board, send these updates in order:

```sh
while IFS= read -r event; do
  curl --fail-with-body --silent --show-error \
    -H 'Content-Type: application/json' --data "$event" \
    http://127.0.0.1:8000/api/v1/booking-events
  printf '\n'
done <<'EVENTS'
{"event_id":"e1","type":"checkout","room":"101","occurred_at":"2027-01-10T10:00:00Z"}
{"event_id":"e1","type":"checkout","room":"101","occurred_at":"2027-01-10T10:00:00Z"}
{"event_id":"e2","type":"checkin","room":"102","occurred_at":"2027-01-10T14:00:00Z"}
{"event_id":"e3","type":"checkout","room":"102","occurred_at":"2027-01-10T09:00:00Z"}
EVENTS
```

Expected outcomes are `applied`, `duplicate`, `applied`, and `ignored_stale`. Room 101 ends Dirty with one pending turnover. Room 102 ends Occupied. For equal timestamps, the lexicographically greater event ID wins. A new check-in cancels pending work from the prior room cycle and retains its history. A newer checkout for a Ready room is recorded without reopening it.

The API uses `HOTEL_TIMEZONE` to put today's arrivals first within each status group. It orders by upcoming arrival time, breaking ties by room number. Reset calculates new sample dates from the hotel's current day.

The board clock and countdowns advance between API refreshes. **Last synced** shows when the board last loaded successfully. Dirty rooms get an arrival notice in the final hour before the scheduled time and an overdue notice once it passes. At hotel midnight the board refreshes its arrival order, and preferences disappear when their stored expiry is reached.

## Deployment preparation

1. **Neon.** After deployment approval, create a dedicated demo database. Set Render's secret `DATABASE_URL` to its direct connection string with `sslmode=require`.
2. **Render.** Use the free web service in [render.yaml](render.yaml) or use its build and start commands in the dashboard. Keep the Render root at the repo root. The build installs locked dependencies, runs Alembic, and seeds an empty database. The start command binds to Render's `PORT`, and `/health` checks the database. Set `ALLOWED_ORIGINS` to the exact HTTPS Vercel origin. If live AI is enabled, set the selected provider's key on Render.
3. **Vercel.** Set Root Directory to `frontend`, preset to Vite, Build Command to `npm run build`, and Output Directory to `dist`. Set `VITE_API_URL` to the HTTPS Render origin before building. The [SPA rewrites](frontend/vercel.json) support direct visits and refreshes on `/staff`, `/staff/inbox`, `/demo`, and `/guest`.
4. **Verify the public URL.** Open each route directly on a phone. Run checkout → assign → clean, refresh in a fresh session, then restart the API and confirm the room state persisted in Neon. Check `/health` after the restart and keep the demo available for the take-home's required two weeks.

Use fictional data only. Everyone with the public link shares the same board and reset action. A free Render service can take a moment to wake.
