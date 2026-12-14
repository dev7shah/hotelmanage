# Butler Housekeeping Board

A small hotel housekeeping board with room checkout, cleaner assignment, cleaning completion, and one AI feature. The guest demo accepts typed requests in English. Valid housekeeping tasks and notes reach the board, and unclear requests or provider failures go to the staff inbox.

## Run locally

Use Docker Compose, Python 3.12+, uv, and Node.js 22.12+. From the repository root:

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

Open http://127.0.0.1:5173/. The local launcher listens on loopback and requires a local database. The regular API entry point always checks the reviewer key, including when started on a developer's machine.

On the hosted demo, the full reviewer URL opens the Board, Inbox, and Guest demo without an account or setup. Everyone with that link shares one fictional hotel and can see each other's changes. The front end reads the key from the URL fragment, stores it in the current tab, and sends it in the Authorization header. Share the full link privately with reviewers. The booking endpoint uses a separate server-side key.

## Cloudflare Workers AI

From your Cloudflare dashboard, open **Workers AI → Use REST API**. Create a Workers AI API token for your account and copy the Account ID. Keep the account on Workers Free for the demo. [Cloudflare REST setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/) · [Free allowance](https://developers.cloudflare.com/workers-ai/platform/pricing/)

Set these in the ignored `backend/.env` file for local use or in the Render backend environment for hosting.

```dotenv
CLOUDFLARE_ACCOUNT_ID=your-account-id
CLOUDFLARE_API_TOKEN=your-workers-ai-token
CLOUDFLARE_MODEL=@cf/meta/llama-3.3-70b-instruct-fp8-fast
```

From `backend/`, run the assignment's mixed request once before running the wider eval.

```sh
uv run --no-sync python -m scripts.eval_ai --case required_mixed_request
```

The backend sends the guest message and extraction schema to Workers AI. It validates the response and checks that tasks and notes are grounded in the message before saving them. Provider errors or unclear outputs leave the original message in the Inbox for review. Cloudflare has a 25-second total request deadline, and the browser allows 35 seconds for a receipt. Retrying the same draft in the same tab reuses the submission ID. Restart the backend after changing its environment.

## Demo

1. Open **Guest demo** on a fresh board and send “Can I have extra towels, and please skip cleaning today?” The request uses room 101's active stay.
2. Open room 101 to find the resulting task and note. If the provider is unavailable, open **Inbox** to review the preserved message and add the task and note manually.
3. Check out room 101. It moves to Dirty with one turnover task. Assign a cleaner and mark the turnover done. The room moves to Ready.

Demo reset works only when `DEMO_RESET_ENABLED=true`. It clears the shared fictional board and restores the ten sample rooms. Today's arrivals come first within each status group, using the hotel calendar and room number as the tie-breaker.

The fictional hotel's defaults are `Europe/London`, check-in opens at `15:00`, and checkout is due by `11:00`. Set `HOTEL_TIMEZONE`, `HOTEL_CHECKIN_TIME`, and `HOTEL_CHECKOUT_TIME` on the API to change them. Seeded arrivals use check-in opening as the room-preparation target. A guest can arrive later or check out earlier. Room status follows checkout, check-in events, and task completion. The clock only updates timing labels.

### Booking update sample

Set `BOOKING_EVENT_KEY` to a distinct random value of 32+ characters in the backend environment before startup. From a freshly seeded board, send these in order from a shell with the same value.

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
npx --no-install tsc -b
npm run build
```

The suite migrates the separate `TEST_DATABASE_URL`. Compose creates `butler_test` when it initializes a new volume. Tests mock model calls. The app can run without an AI key, with custom requests routed to staff review in that case.

## Deploy

1. Create a dedicated fictional-demo database on Neon Free. Set Render's secret `DATABASE_URL` to the Neon connection string with TLS enabled. [Neon plans](https://neon.com/docs/introduction/plans)
2. Run the [Render blueprint](render.yaml) from the repo root. Its build installs locked Python dependencies, runs `alembic upgrade head`, and seeds an empty database. It generates separate reviewer and booking keys and uses `/health` to check connectivity. Set a provider key only in the backend environment when ready to verify live AI. [Backend environment](backend/.env.example)
3. On Vercel use `frontend` as the root directory, the Vite preset, and `dist` as the output. Set `VITE_API_URL` to the HTTPS Render origin. Set Render's `ALLOWED_ORIGINS` to the exact Vercel production origin. If you change a Vite environment variable, rebuild. [Vite deployment](https://vercel.com/docs/frameworks/frontend/vite)
4. Open a fresh browser profile with `https://your-demo.example/#review=YOUR_REVIEWER_KEY` and run the full walkthrough. Reload `/staff`, `/staff/inbox`, and `/guest`. Verify `/health` and that a room change survives an API restart. Confirm a real mixed request with the configured provider before describing AI as verified.
5. Keep the demo available for at least two weeks. Render Free can sleep after 15 idle minutes, so the first load may take a minute. Neon Free can also suspend idle compute. Check remaining workspace quotas before sharing. [Render Free limits](https://render.com/docs/free) · [Neon Free limits](https://neon.com/docs/introduction/plans)

See [architecture](docs/architecture.md) for the transaction model and [submission note](docs/submission-note.md) for the handoff.
