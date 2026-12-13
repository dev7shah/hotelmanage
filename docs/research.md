# Butler AI Housekeeping Board

The take-home brief defines the scope: a small, mobile-friendly housekeeping board, an API that stores rooms and tasks, and one AI feature. The exercise is designed for 4–6 hours and is due five days after receipt. Python is preferred for the back end.

## What the exercise requires

| Requirement | What the reviewer should be able to do |
| --- | --- |
| Mobile room board | See 10 fictional rooms, including 101, 102 and 103, grouped by **Occupied**, **Dirty** and **Ready**. Tap a room to see its details and reach cleaner assignment, checkout or **Mark cleaned** in one or two taps when the action is available. |
| API-backed turnover | Check out a guest and see the room move from **Occupied** to **Dirty** with one cleaning task. Assign a cleaner and complete that task to move the room to **Ready**. The board reads rooms and tasks from the API and sends every change through it. |
| AI guest request | Submit “Can I have extra towels, and please skip cleaning today.” A delivery task and a note appear on the correct room. The task starts open, and the note applies to that guest’s stay for the requested day. |
| Staff review | Submit an unclear request or simulate an LLM failure. Staff can find the original message and act on it. Preserve what the guest wrote and leave fields such as towel quantity blank when the guest gives no value. |
| Interface and API details | The board is readable on a phone and handles loading, empty and error states. The API uses clear names, a simple data model, sensible validation and helpful errors. |

## Implementation choices for the exercise

- Use a small web form to simulate a guest request, with the room supplied by the demo context. The staff board shows open tasks, active notes and any requests that need review. A compact review panel can display the original text and let staff record the right task or note.
- Save the original request before calling the LLM. Validate the structured result before creating tasks or notes. Route unclear requests, timeouts and invalid results to staff review. Keep request processing, task completion and room status as separate pieces of state.
- Save checkout and its cleaning task together. Completing the turnover task moves the room to **Ready**. Completing a towel delivery only closes that task. Keep guest instructions visible through cleaner reassignment and clear them from the active room view when the guest checks out.
- Cover the turnover flow, a successful task-and-note extraction, and a failed extraction that preserves the original message with a few focused tests. Verify those flows on the public dashboard at phone width.

## How Butler’s product informs those choices

| Product observation | How it applies to the exercise |
| --- | --- |
| Butler routes guest messages into trackable work with clear ownership. Staff explicitly resolve requests. | Put the assigned cleaner, open work and completion action where staff can see them on the board. [Request routing](https://heybutler.io/blog/guest-request-routing-sla-alerts) · [Request resolution](https://heybutler.io/blog/resolve-conversation-response-time-metrics) |
| Butler surfaces guest preferences where staff work and carries context across shift handovers. | Show active guest notes in room details and keep them visible when the assigned cleaner changes. [Guest preferences](https://heybutler.io/blog/sandals-butler-preferences-ignored) · [Shift handover](https://heybutler.io/blog/butler-shift-handover-guest-conversations) |
| Butler hands requests that need judgment to staff with the original conversation. | In review, show the guest’s exact message and its room alongside the staff action. [Staff handoff](https://heybutler.io/blog/multilingual-guest-answers-butler-handoff) |
| Butler serves guests through channels including WhatsApp and web, with staff working in the Butler app. | A web form feeds the same kind of request into the housekeeping board and fits the public demo. [Butler Operations](https://heybutler.io/butler-operations) |

## Optional stretch goals

Try these after the required flows work well end to end.

| Goal | Expected behavior |
| --- | --- |
| Messy booking updates | A duplicate checkout event `e1` leaves room 101 **Dirty** with one cleaning task. Room 102 stays **Occupied** when checkout `e3` arrives after check-in `e2` but has an earlier `occurred_at`. |
| Arrival priority | Show rooms with a guest arriving today first. |

## Submission and walkthrough

- Reply to Butler’s email with a public dashboard link that works without an account or setup. Keep it live for at least two weeks and keep API keys private.
- Record a demo of up to five minutes. Show checkout, assignment and cleaning on a phone. Submit the combined towels-and-cleaning message to show the task and note, then use a separate unclear request to show staff review.
- Include a short note covering decisions, trade-offs, unfinished work, what you would do next and how you used AI tools. Be ready to explain the code and make a small change during the interview.
