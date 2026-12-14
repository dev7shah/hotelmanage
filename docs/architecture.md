# Housekeeping board architecture

The React frontend uses one FastAPI service and one PostgreSQL database. Alembic owns the schema. The staff board and inbox share the same data as the typed Guest demo.

## Rooms and tasks

| Action | Database change |
| --- | --- |
| Checkout | Clear the active stay, mark the room Dirty, and create one pending turnover task in the same transaction. |
| Assign, reassign, or unassign | Update the cleaner on the pending task. |
| Complete turnover | Mark the task complete and set the room to Ready in the same transaction. |
| Complete a service task | Record task completion. The room keeps its current status. |
| Booking check-in | Mark the room Occupied, create a new stay ID, and cancel pending work from the prior stay or turnover. Preserve request and note history. |

The room stays locked while an operational mutation checks the active stay or changes its tasks. A partial unique index enforces one pending turnover task per room. Booking handling takes a shared reset lock before the room lock. Demo reset takes the exclusive reset lock and locks rooms by ID before reseeding.

Booking updates use a unique event ID and compare `(occurred_at, event_id)` within each room. Identical repeats are acknowledged without reapplying changes. Reusing the ID for a different payload returns a conflict. Older arrivals are recorded as stale. A redundant checkout on a Ready room leaves it Ready.

## Guest requests and review

The API checks the stay ID and commits the original request before calling Cloudflare Workers AI. A submission ID makes retries safe. Cloudflare has a 25-second total request deadline and runs with no open database transaction. The API grounds the structured result against the original text, then rechecks the stay in a second transaction before creating tasks or notes. Ambiguous, unsupported, timed-out, or invalid requests stay in the inbox for staff review. Staff can correct suggestions or dismiss a request. The guest endpoint returns a receipt with the processing state. The browser keeps an unconfirmed draft and its submission ID in the current tab for an explicit retry.

The demo prefers occupied room 101 and can choose another occupied room when needed. A request from a screen left open during checkout or reset is rejected if the stay has changed. The guest confirms any retry from the newly displayed room.

## Hotel time and synchronization

The hotel defaults to London time, a 15:00 check-in opening, and an 11:00 checkout deadline. The backend uses the hotel calendar to order today's arrivals and to expire same-day preferences at local midnight. PostgreSQL stores timestamps as instants. The board reads timezone and server time from API headers. A browser clock advances labels, while successful fetches update the sync status. The board polls every 30 seconds and invalidates cached data after mutations. At hotel-local midnight it also refreshes date-sensitive board data. Dirty age comes from the turnover task timestamp and arrival urgency comes from the scheduled arrival.

## Access and deployment

The local launcher binds to loopback, accepts only local frontend origins for keyless requests, and requires a local database. The normal API entry point checks the reviewer bearer on all operational routes. The hosted link opens a shared fictional board with one credential for its reviewers. The booking endpoint uses a separate bearer. The reset switch should only be enabled on fictional demo data.

Provider credentials and database access stay on the backend. The API has a 64 KiB body limit and process-local guest request rate limits. These limits reset with the API process. The hosted demo should contain fictional data only.

See the [README](../README.md) for local commands, the exact booking sample, and the hosting walkthrough.
