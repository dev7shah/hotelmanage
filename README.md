# Butler Housekeeping Board

A React board for hotel room turnover, with a guest request form and a staff review inbox. FastAPI stores rooms, assignments, tasks, booking updates, and guest requests in PostgreSQL.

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

Open the [board](http://127.0.0.1:5173), [API docs](http://127.0.0.1:8000/docs), or [health endpoint](http://127.0.0.1:8000/health). The seed command fills an empty database. The **Reset demo** button replaces the shared fictional board after confirmation.

The inbox labels seeded requests **Demo example**. Guest submissions without a working provider preserve the original message and go to staff review. Provider keys belong in the backend environment.

## Verify

```sh
# From backend/
uv run --no-sync pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .

# From frontend/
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

## Deployment preparation

1. **Neon.** After deployment approval, create a dedicated demo database. Set Render's secret `DATABASE_URL` to its direct connection string with `sslmode=require`.
2. **Render.** Use the free web service in [render.yaml](render.yaml) or use its build and start commands in the dashboard. Keep the Render root at the repo root. The build installs locked dependencies, runs Alembic, and seeds an empty database. The start command binds to Render's `PORT`, and `/health` checks the database. Set `ALLOWED_ORIGINS` to the exact HTTPS Vercel origin. If live AI is enabled, set the selected provider's key on Render.
3. **Vercel.** Set Root Directory to `frontend`, preset to Vite, Build Command to `npm run build`, and Output Directory to `dist`. Set `VITE_API_URL` to the HTTPS Render origin before building. The [SPA rewrites](frontend/vercel.json) support direct visits and refreshes on `/inbox` and `/guest`.
4. **Verify the public URL.** Open each route directly on a phone. Run checkout → assign → clean, refresh in a fresh session, then restart the API and confirm the room state persisted in Neon. Check `/health` after the restart and keep the demo available for the take-home's required two weeks.

Use fictional data only. Everyone with the public link shares the same board and reset action. A free Render service can take a moment to wake.
