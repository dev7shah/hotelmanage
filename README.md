# Butler Housekeeping Board

A small hotel housekeeping board with room checkout, cleaner assignment, cleaning completion, and one AI feature. The guest demo accepts a typed request. Valid housekeeping tasks and notes reach the board, and unclear requests or provider failures go to the staff inbox.

## Run locally

Use Docker Compose, Python 3.12+, uv, and Node.js 22.12+. From the repository root:

```sh
docker compose up -d --wait postgres
cd backend
cp -n .env.example .env
uv sync --locked
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.seed

export REVIEWER_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export BOOKING_EVENT_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export DEMO_RESET_ENABLED=true
printf 'Open http://127.0.0.1:5173/#review=%s\n' "$REVIEWER_KEY"
uv run --no-sync uvicorn app.main:app --reload
```

In a second terminal from the repository root:

```sh
cd frontend
cp -n .env.example .env
npm ci
npm run dev
```

Open the printed reviewer URL. The board, inbox, and Guest demo use that shared access in the current tab. Reviewers need only the URL. The key stays in a URL fragment and tab storage, and the frontend sends it in the Authorization header. Treat the reviewer URL as a credential, and use fictional data in the demo. Store the backend keys in server-side configuration. The booking endpoint uses its own key.

## Demo

1. Check out room 101. It moves to Dirty and gets one turnover task.
2. Open the room, assign a cleaner, and mark the task done. The room moves to Ready.
3. Open **Guest demo**, type “Can I have extra towels, and please skip cleaning today?”, and send. See the resulting task and note on the board, or review the preserved message in the Inbox if the provider was unavailable.

Demo reset works only when `DEMO_RESET_ENABLED=true`. It clears the shared fictional board and restores the ten sample rooms. Today's bookings come first within each status group. Demo rooms share a 15:00 hotel-local check-in opening.

### Booking update sample

From a freshly seeded board, send these in order from a shell that has the configured `BOOKING_EVENT_KEY`:

```sh
while IFS= read -r event; do
  curl --fail-with-body --silent --show-error \
    -H "Authorization: Bearer $BOOKING_EVENT_KEY" \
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

Room 101 should end Dirty with one pending turnover task. Room 102 should end Occupied.

## Verify

```sh
# From backend/
uv run --no-sync pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .

# From frontend/
npm test
npm run build
```

The suite migrates the separate `TEST_DATABASE_URL`. Compose creates `butler_test` when it initializes a new volume. Tests mock model calls. The app can run without an AI key, with custom requests routed to staff review in that case.

## Deploy

1. Create a dedicated fictional-demo database on Neon. Set Render's secret `DATABASE_URL` to its TLS connection string.
2. Run the [Render blueprint](render.yaml) from the repo root. It applies migrations, seeds an empty database, generates the two access keys, and checks `/health`. Configure one AI provider on Render using [the backend environment example](backend/.env.example).
3. On Vercel use `frontend` as the root directory, the Vite preset, and `dist` as the output. Set `VITE_API_URL` to the HTTPS Render origin, and set Render's `ALLOWED_ORIGINS` to the exact Vercel origin.
4. Share `https://your-demo.example/#review=YOUR_REVIEWER_KEY`. Confirm the full walkthrough in a fresh browser tab. Keep the demo online for the required two weeks.
