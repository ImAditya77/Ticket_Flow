# TicketFlow — Smart event and ticket booking system

Technical design and implementation guide • Aditya Dixit • 26 December 2026 • Design v1.0

## Product brief

TicketFlow lets customers discover an event, hold adjacent seats and receive individual digital tickets after simulated payment. Organisers publish inventory and validate entry. Administrators control who can sell and which events appear.

### The problem to solve

Two customers can see A10 as available at the same instant. A seat map can become stale before either person clicks. The booking service must decide who gets the seat and return a useful recovery path to everyone else.

> **The central rule** — For each event and physical seat, at most one active hold or confirmed allocation can exist. A request for several seats succeeds or fails as a unit.

### Scope for the first 15 days

|Area|MVP commitment|Later work|
|---|---|---|
|Discovery|City, category, date and price filters. Event details and seat map.|Favourites and personalised suggestions.|
|Booking|Five-minute holds, live updates, simulated checkout and cancellation.|Real payments, refunds and a FIFO waitlist.|
|Admission|One QR per seat, PDF download and online validation.|Offline scanning and reconciliation.|
|Operations|Create and approve events, inspect sales and attendance.|Advanced charts, audit search and bulk exports.|
|Capacity|One API process with MySQL as the authority.|Shared messaging and a virtual waiting room.|

### How to use this guide

Pages 3–5 describe the customer journey, permissions and architecture. Pages 6–9 define the data model and transactional rules. Pages 10–13 specify the interfaces and seat selection. Pages 14–17 cover setup, testing, delivery and references.

The examples are fictional. All routes, schemas, test outcomes and schedules are design proposals. No implementation, deployment or performance result is asserted.

## From discovery to admission

Consider a fictional Arijit Singh concert at Ekana Stadium in Lucknow on 15 February 2027. The venue offers 10,000 seats across VIP (₹5,000), Gold (₹2,500) and Silver (₹1,000). Aditya wants two Gold tickets.

### A complete booking

|Step|Customer action|System response|
|---|---|---|
|01   Discover|Filter concerts in Lucknow by date and budget.|Show published events with venue, starting price and remaining availability.|
|02   Inspect|Open the concert and check entry rules.|Show poster, local start time, event description and the seat map.|
|03   Select|Choose A10 and A11, then reserve.|Check both seats together. Return hold R81, the price breakdown and its deadline.|
|04   Pay|Review the total and select simulated success.|Commit one booking and two tickets. Show the same result on a retry.|
|05   Collect|Open My Bookings.|Display both QR codes and offer a PDF for each attendee.|
|06   Enter|Present A10 at the correct gate.|Mark A10 used. A11 remains valid for the second guest.|

### What the customer pays

|Line item|Calculation|Amount|
|---|---|---|
|Gold seats|2 × ₹2,500|₹5,000|
|Convenience fee|Illustrative flat fee per booking|₹100|
|Total|₹5,000 + ₹100|₹5,100|

> **Price agreement** — The server calculates the quote in integer paise. It stores 250000 per seat and 10000 for the fee. Checkout must match the quoted 510000 paise even if the organiser later edits prices for other seats.

## Roles and application screens

Use three roles. Public visitors can browse. Require a signed-in customer to hold a seat. Each protected operation checks the current account, its role and its relationship to the requested record.

### Permission matrix

|Operation|Customer|Organiser|Admin|
|---|---|---|---|
|Browse published events|Yes|Yes|Yes|
|Hold, pay and view tickets|Own only|No|No|
|Request cancellation|Own only|No|Supervised|
|Create and edit inventory|No|Own events|All events|
|Read attendee and sales data|No|Own events|All events|
|Validate an entry ticket|No|Own events|All events|
|Approve events and organisers|No|No|Yes|
|Suspend users and audit activity|No|No|Yes|

### Twelve screens for the MVP

|Screens|What must be possible|
|---|---|
|01–03   Discovery|Home and explore share filters. Event details explain prices and rules. A combined login and registration screen returns users to the event.|
|04–06   Purchase|Seat map supports group selection. Checkout shows the deadline and fees. Payment status distinguishes success, failure and an uncertain result.|
|07–09   Account|Booking history groups upcoming and past events. Ticket view offers PDF download. Profile supports name and mobile edits.|
|10–12   Operations|Organiser dashboard includes an event editor and sales summary. Gate scanner checks a QR. Admin review approves organisers and events.|

### Publishing policy

Start each event in DRAFT. An approved organiser submits it for review. An admin publishes it or returns it with a reason. Freeze the seating layout after the first hold. A cancelled event stops new sales and scans, even while cancellation records are being processed.

## System architecture

Build a modular monolith. A single FastAPI service owns the transaction boundary. React renders server data and keeps temporary choices in the browser. MySQL stores the authoritative state.

```mermaid
flowchart TD
 React <-->|HTTPS and WSS| FastAPI
 FastAPI --> Services
 Services -->|SQLAlchemy| MySQL
```

### Responsibilities and boundaries

|Component|Responsibilities|
|---|---|
|React and Tailwind CSS|Render responsive pages, display countdowns, reconnect sockets and restore server state after a page reload.|
|FastAPI routers|Validate request shapes, resolve the authenticated account and translate business errors into HTTP responses.|
|Domain services|Apply reservation, pricing, payment, cancellation and admission rules inside explicit SQLAlchemy transactions.|
|MySQL and Alembic|Use InnoDB tables, foreign keys, unique keys and versioned migrations. Repositories share the service’s session.|
|Background work|Find expired holds, release eligible seats and publish changes after commit. Generate PDFs from confirmed records.|

> **Failure boundary** — If a broadcast fails after checkout, the booking remains confirmed. The next inventory refresh repairs the display. A failed PDF render can be retried without another payment.

## Relational data model

Separate physical locations from event inventory. A10 can be sold for Monday’s match and Tuesday’s concert independently. Each event represents one scheduled performance.

```mermaid
erDiagram
 VENUES ||--o{ SEATS : contains
 VENUES ||--o{ EVENTS : hosts
 USERS ||--o{ EVENTS : organises
 EVENTS ||--o{ EVENT_SEATS : offers
 SEATS ||--o{ EVENT_SEATS : maps
 RESERVATIONS ||--|{ RESERVATION_ITEMS : contains
 EVENT_SEATS ||--o{ RESERVATION_ITEMS : appears_in
 RESERVATIONS ||--o{ PAYMENTS : receives
 RESERVATIONS ||--o| BOOKINGS : becomes
 BOOKINGS ||--|{ TICKETS : generates
```

### Entity dictionary

|Table|Important fields and relationships|
|---|---|
|users|id, name, normalised email, password_hash, phone, role, account_status, created_at.|
|venues / seats|Venue has city and timezone. Each seat has venue_id, section, row_label, seat_number and aisle_block.|
|events|id, organiser_id, venue_id, title, category, description, banner_url, starts_at, sales_close_at, status.|
|event_seats|id, event_id, seat_id, tier, price_paise, status, reservation_id, reserved_until, booking_id, version.|
|reservations|id, customer_id, event_id, status, expires_at, fee_paise, total_paise and created_at.|
|reservation_items|reservation_id, event_seat_id and locked_price_paise. Keep this history after release.|
|payments|id, reservation_id, amount_paise, status, attempted_at and simulation reference.|
|bookings|id, public_code, reservation_id, payment_id, status, confirmed_at and cancelled_at.|
|tickets|id, booking_id, event_seat_id, token_digest, status, used_at and verified_by.|
|audit_logs|actor_id, action, resource_type, resource_id, reason, request_id and timestamp.|

## Integrity and lifecycle rules

Use BIGINT primary keys internally and opaque identifiers in public links. Store times as UTC with microsecond precision. Show venue-local times to customers. Use integer paise for all INR amounts.

### Constraints to enforce in migrations

|Relation|Key or constraint|Why it matters|
|---|---|---|
|users and seats|Unique email. Unique (venue_id, section, row_label, seat_number).|Avoid duplicate accounts and ambiguous seat labels.|
|event_seats|Unique (event_id, seat_id). Index (event_id, status, tier).|One current allocation per performance and seat.|
|reservations|Index (status, expires_at). Unique pair of reservation and seat in items.|Find expired groups and prevent repeated items.|
|bookings|Unique reservation_id, payment_id and public_code individually.|One confirmation per hold and one use per successful payment.|
|tickets|Unique token_digest and unique (booking_id, event_seat_id).|Keep void tickets after resale. Each new sale gets a fresh token.|
|request_keys|Unique (user_id, operation, key). Store payload digest and result reference.|Recover prior results when a response is lost.|

### Allowed inventory states

|State|Required values|Allowed next state|
|---|---|---|
|AVAILABLE|No reservation, deadline or booking.|RESERVED or UNAVAILABLE|
|RESERVED|Reservation and deadline set. No booking.|BOOKED or AVAILABLE|
|BOOKED|Booking set. Clear hold fields.|AVAILABLE after valid cancellation|
|UNAVAILABLE|No allocation. Organiser has blocked sale.|AVAILABLE before sales close|

> **Consistency check** — Add database checks for valid field combinations and non-negative prices. Before publishing, verify that every physical seat belongs to the event venue. Increment the seat version on every visible change.

## Reserving seats safely

A five-minute hold is an expiring record. The database lock lasts only for the transaction that writes it. The customer’s browser can close without leaving a database transaction open. [1–3]

### Transaction procedure

1. Authenticate the customer. Reject empty requests, duplicates and seats outside the event. Claim the idempotency key. Take a shared lock on the event and check that sales are open.

2. Resolve immutable inventory IDs and lock each requested row by primary key in ascending order. Read the database clock after waiting. Recheck the sales cutoff and require every row to be available.

3. If a hold has expired, roll back, run the group release procedure on page 9 and retry the whole request. If a live conflict remains, return 409 with the conflicting seat labels.

4. Insert the reservation and its items. Assign the same expiry to every seat. Verify the update count equals the number requested. Commit once, then publish the resulting changes.

### SQL fragment inside the transaction

```
-- Repeat this locking read for each sorted inventory ID.
SELECT id, status, reservation_id, reserved_until, price_paise
FROM event_seats WHERE id = :id AND event_id = :event FOR UPDATE;

-- After validation and insertion of the parent reservation
UPDATE event_seats
SET status = 'RESERVED', reservation_id = :hold,
    reserved_until = :deadline, version = version + 1
WHERE event_id = :event AND id IN (:a, :b) AND status = 'AVAILABLE';
```

### When Aditya and Rahul both request A10

|Order|Aditya’s transaction|Rahul’s transaction|
|---|---|---|
|1|Locks A10 and reads AVAILABLE.|Waits for the same locking read.|
|2|Writes R81 and commits.|Obtains the lock and sees R81.|
|3|Receives the five-minute deadline.|Rolls back and receives 409 SEAT_TAKEN.|

> **Recovery** — Use a fresh session for each retry. On deadlock, roll back and retry with bounded jitter. After a small retry budget, return a retryable error. Never retry a genuine seat conflict automatically.

## Expiry, payment and cancellation

For existing holds, lock the event in shared mode, then the reservation, then its seats in sorted order. Lock the booking and tickets afterwards if needed. Event cancellation takes an exclusive event lock first.

### The five-minute boundary

For a hold created at 10:00:00 UTC, accept confirmation only when the database time sampled after locking is earlier than 10:05:00. Equality counts as expired. Close new holds five minutes before the sales cutoff so every accepted customer receives the full window.

The cleanup job selects overdue IDs in batches. For each ID, recheck ACTIVE and expiry under lock. Release only rows still pointing to that reservation, mark it EXPIRED and commit. Manual release uses the same guards with RELEASED. A stale worker cannot clear a newer hold.

### Simulated payment as one operation

|Condition|Server decision|
|---|---|
|Same key and payload|Replay the recorded result. A different payload under that key returns 409 KEY_REUSED.|
|Already confirmed|Return the existing booking to its owner, even if a different key arrives. Never insert another success.|
|Invalid or expired hold|Reject before charging. Verify ownership, event state, deadline, item count and every seat pointer.|
|Simulated failure|Record one FAILED attempt and its response. Keep the hold until expiry. A deliberate retry uses a new key.|
|Simulated success|Write payment, booking and tickets. Change every seat to BOOKED and the hold to CONVERTED. Save the result and commit together.|

### Cancellation and resale

Proposed MVP policy allows full cancellation before the event starts if every ticket is unused. Lock and recheck the booking and tickets, void all codes, reverse the simulated payment and clear matching seat allocations. Preserve booking history. Repeating the request returns the same cancellation.

> **Real payments are a separate milestone** — An external gateway needs a pending state, verified callbacks, reconciliation and a late-payment refund policy. Keep network calls outside seat-lock transactions.

## REST API reference

Prefix all HTTP routes with /api. Use JSON except for file downloads. Protected routes resolve the actor from a bearer token. The following contract combines simulated payment and booking confirmation in one write.

### Identity and event discovery

|Method and path|Access and behaviour|
|---|---|
|POST /auth/register|Public. Accept name, email, mobile and password. Create a customer only.|
|POST /auth/login|Public. Verify credentials and issue an access token and refresh session.|
|POST /auth/refresh|Rotate a valid refresh session. Reject revoked sessions.|
|POST /auth/logout|Revoke the current refresh session and clear its cookie.|
|GET or PUT /users/me|Authenticated. Read a profile or update permitted fields only.|
|GET /events|Public. Filter by q, city, category, date and max_price_paise. Return a page and next cursor.|
|GET /events/{id}|Public for published events. Return venue, start time, rules and price bands.|
|GET /events/{id}/seats|Public for on-sale events. Return seat IDs, labels, status, prices and versions by section.|

### Customer operations

|Method and path|Result|
|---|---|
|POST /reservations|201 with the held seats, total and deadline. Require Idempotency-Key.|
|GET /reservations/{id}|Return current state and server time to restore checkout.|
|DELETE /reservations/{id}|Release the caller’s active hold. Safe to repeat.|
|POST /bookings/confirm|Run the simulator and confirm atomically. Require Idempotency-Key.|
|GET /bookings/me|Paginated history with status and ticket references.|
|POST /bookings/{id}/cancel|Apply cancellation rules and return the final status.|
|GET /tickets/{id}|Owner only. Return event, seat and current ticket status.|
|GET /tickets/{id}/download|Owner only. Return a printable application/pdf for a valid ticket.|

## Request and response examples

These illustrative messages use event 101 and inventory IDs 410 and 411. Seat labels are display values. The server derives the customer, price and deadline.

### Reserve both seats

```
POST /api/reservations
Idempotency-Key: hold-8c91
Content-Type: application/json

{"event_id": 101, "event_seat_ids": [410, 411]}

HTTP 201
{"id": "R81", "status": "ACTIVE", "seats": ["A10", "A11"],
 "server_time": "2027-02-01T10:00:00Z",
 "expires_at": "2027-02-01T10:05:00Z",
 "subtotal_paise": 500000, "fee_paise": 10000,
 "total_paise": 510000, "currency": "INR"}
```

### Confirm the simulated payment

```
POST /api/bookings/confirm
Idempotency-Key: pay-297b
Content-Type: application/json

{"reservation_id": "R81", "simulation": "SUCCESS"}

HTTP 201
{"booking_id": "TF-2027-001245", "status": "CONFIRMED",
 "ticket_ids": ["T91", "T92"], "total_paise": 510000}
```

### How the interface should recover

|Response|Action|
|---|---|
|401 or 403|Renew an expired session once. For a denied role, stop and show the relevant permission message.|
|409 SEAT_TAKEN|Refresh the map. Keep unaffected choices as local selections and ask the user to choose replacements.|
|410 HOLD_EXPIRED|Disable payment and return to current inventory.|
|422 INVALID_SELECTION|Explain duplicate IDs, invalid quantities or missing fields.|
|Timeout or 503|Look up the hold or retry the same payload with the original key. Show a pending state while the outcome is uncertain.|

## Live inventory and group seating

Open /ws/events/{event_id} for each event map. The backend sends public seat changes after commit. A socket message never grants ownership. The reservation response establishes the customer’s hold.

### Example of a single committed change

```
{"event": "seat_status_updated", "event_id": 101,
 "changes": [{"id": 410, "status": "RESERVED", "version": 7},
             {"id": 411, "status": "RESERVED", "version": 4}]}
```

### Keeping the map accurate

Subscribe and buffer changes before fetching a snapshot. Apply only versions newer than each seat’s snapshot. On reconnect, repeat the sequence. Refresh periodically and on tab focus to catch missed broadcasts. Show a reconnecting indicator during outages.

Calculate remaining time from expires_at and server_time using elapsed time on the client. Fetch the reservation again when a sleeping tab wakes. At zero, disable checkout and verify the outcome with the server.

A1 and A7 booked. A2–A6 suggested. A8 available. Green available, red booked, yellow held, blue selected and grey blocked.

### Finding adjacent seats

Within each tier, split seats by section, row and aisle block. Sort by physical position. Reset the current run at each missing seat number, blocked seat or occupied seat. When the run reaches the requested size k, score the last k seats by distance from the row centre.

For five friends in the example, A2–A6 is the only valid block. Break ties by row and first seat number. A scan over preordered seats takes O(n) time and O(1) extra space when retaining just the best window. Sorting unsorted input first takes O(n log n).

> **Scope decision** — Ship manual group booking first. Add recommendations after the reservation tests pass. Every suggestion must still go through the same all-or-nothing reservation endpoint.

## Organiser tools and ticket entry

Issue one ticket per confirmed seat. A booking for two friends produces two independently scannable credentials. The PDF contains event details, local time, venue, tier, seat label, booking code and an individual QR.

### Management routes under /api

|Method and path|Authorisation and effect|
|---|---|
|POST /events|Approved organiser or admin creates a draft.|
|PUT /events/{id}|Owner or admin updates a draft, including a validated banner reference.|
|PUT /events/{id}/inventory|Owner or admin sets sections, tier prices and capacity before publication.|
|POST /events/{id}/submit|Owner requests review after inventory checks.|
|POST /admin/events/{id}/review|Admin records approval or rejection with a reason.|
|PUT /admin/users/{id}/status|Admin approves organisers or suspends an account. Record the decision.|
|GET /events/{id}/stats|Owner or admin reads sales, occupancy and attendance.|
|POST /tickets/validate|Authorised event staff submit event_id and the QR credential.|

### One scan, one admission

1. Generate a random opaque token per ticket. Store its digest for lookup. Keep the printable QR in a protected ticket asset or store its token encrypted for authorised reprints. Exclude raw credentials from logs.

2. Authenticate the scanner and verify event ownership. Resolve the token, lock the event for shared access, then lock the booking and ticket. Recheck event, entry window, booking status and ticket validity.

3. Update only a VALID ticket to USED. Record the verifier and time. Require one changed row and commit before displaying “Admit”. Reject duplicate, cancelled, unknown and wrong-event codes. Never admit on a network error.

### Dashboard calculations

Count sold seats from current confirmed bookings and attendance from USED tickets. Occupancy equals sold seats divided by sellable capacity. Exclude blocked seats from capacity. Display a dash for zero capacity. Separate ticket sales from fees and exclude reversals from net totals.

## Repository and local environment

Keep feature logic in services so HTTP routes, cleanup jobs and tests share the same business rules. The paths below describe the proposed repository layout.

### Project structure

|Location|Contents|
|---|---|
|frontend/src/pages|Explore, event details, seat map, checkout, account, tickets and staff screens.|
|frontend/src/components|EventCard, SeatMap, Countdown, PriceSummary and TicketCard.|
|frontend/src/services and hooks|HTTP client, session renewal, socket reconnection and snapshot merging.|
|backend/app/core|Settings, database session factory, authentication and permission checks.|
|backend/app/models and schemas|SQLAlchemy entities and separate request and response models.|
|backend/app/routers|Auth, events, reservations, bookings, tickets and admin endpoints.|
|backend/app/services|Reservations, pricing, checkout, QR generation, PDF rendering and admission.|
|backend/app/tasks and websocket|Expiry worker and event subscription manager.|
|backend/migrations and tests|Alembic revisions, fixtures, integration tests and race tests.|
|Repository root|README, .env.example, compose.yaml, docs and .github/workflows/ci.yml.|

### Suggested local setup on Windows 11

Install Git, Docker Desktop and an editor. For native development add Python, Node.js and MySQL. Use FastAPI, SQLAlchemy, a MySQL driver, Alembic, a JWT library, Argon2, qrcode, ReportLab, Pytest and HTTPX. Pin tested dependencies before sharing the repository.

```
# PowerShell, after the proposed Compose services exist
Copy-Item .env.example .env
# Set DATABASE_URL, JWT_SECRET, WEB_ORIGIN and PAYMENT_MODE=mock
docker compose up -d db
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m app.seed
docker compose up --build api web
```

> **Seed data** — Create a synthetic organiser, admin, two customers and two performances sharing one venue. Include blocked seats and two price tiers. Keep test credentials separate from deployment secrets.

## Verification plan

Run transaction tests against an isolated MySQL InnoDB schema using independent sessions. Use Pytest fixtures for setup and deterministic cleanup. Every row below describes an expected result.

### Acceptance tests

|ID|Exercise|Pass condition|
|---|---|---|
|T01|100 customers request A10 together.|One 201, 99 seat conflicts and one active allocation in MySQL.|
|T02|Two users claim different seats.|Both holds commit with the correct owners.|
|T03|Request four seats with one already held.|409 and no new allocation on any of the four.|
|T04|Close the browser and let R81 expire.|The whole group becomes available. Repeating cleanup changes nothing.|
|T05|Confirm exactly at expiry.|410 and no successful payment or ticket.|
|T06|Send the same payment key three times.|One successful payment, one booking and the same ticket IDs.|
|T07|Simulate failure, then retry with a new key.|No booking on failure. Retry succeeds only within the active window.|
|T08|Scan a ticket from two gates at once.|One admission and one rejection. Exactly one usage record.|
|T09|Cancel, resell and scan the old ticket.|Old token is rejected. New ticket remains valid.|
|T10|Try another organiser’s event or an admin route as a customer.|Access denied without exposing attendee data or modifying state.|
|T11|Drop the socket during a seat change.|Reconnection restores the latest version. An older update cannot overwrite it.|
|T12|Race expiry, rebooking and delayed cleanup.|The old worker leaves the new owner’s reservation intact.|

### Running the 100-customer experiment

Use 100 authenticated accounts, distinct request keys and a shared start barrier. Configure the HTTP pool for 100 clients. Measure start-time spread and request latency. Capture statuses, error codes and database counts before cleanup. Repeat with fresh inventory and record server and pool settings.

> **Evidence standard** — A timeout is not a seat conflict. Report all failures and keep the raw test output, commit ID and database assertions. Claim a concurrency result on a résumé only after the measured run supports it.

## Delivery plan and deployment

The 15-day schedule assumes five to six hours per day, or 75–90 hours. It prioritises a working reservation and admission workflow. If time runs short, defer analytics and recommendations first.

### Daily milestones

|Day|Work|Exit check|
|---|---|---|
|01–02|Define scope, create the repository and migrate MySQL.|Seed two events that share a physical seat.|
|03–04|Build authentication, role checks and event APIs.|Customers cannot create or approve events.|
|05–06|Build React discovery, event details and the seat map.|Choose several seats by keyboard or touch.|
|07–08|Implement holds, expiry and locking.|Run T01–T05 against MySQL before checkout work.|
|09|Add WebSocket updates and reconnection.|Two browsers converge after a disconnect.|
|10–11|Build simulated payment, QR and PDF output.|Repeated confirmation returns the same tickets.|
|12–13|Add history, cancellation, organiser tools and scanning.|Resell a cancelled seat and reject its previous QR.|
|14|Run integration tests and container builds.|Rebuild on a clean database and retain test logs.|
|15|Prepare demo, documentation and optional AWS staging.|Complete one purchase and gate scan on the target environment.|

### Release procedure

On each pull request, build the React bundle, run backend tests against disposable MySQL, apply migrations from an empty schema and build both images. Before a release, back up existing data and rehearse restoration. Deploy compatible migrations once, then start the API and web containers.

For an optional AWS demo, run the containers on EC2 behind HTTPS with a private MySQL database. Keep one API process while sockets use an in-memory registry. Before scaling out, add shared messaging and coordinate expiry workers. [4]

### Operational checks

Monitor reservation conflicts, lock waits, checkout errors, overdue holds, socket reconnects and rejected scans. If expiry falls behind, check worker logs and database connectivity. Run the guarded cleanup job again. Never clear every reserved seat with an unconditional update.

## Security, extensions and references

Treat the MVP as a demonstration with synthetic customer data and simulated money. Review privacy, operational controls and gateway requirements separately before accepting real customer payments.

### Security checklist

Use a password hashing library with Argon2 and issue short-lived access tokens. Validate the configured signing algorithm, issuer, audience and expiry. Check current account status on protected requests. Store refresh sessions server-side with revocation and rotation. [5]

Use HTTPS and WSS. Restrict browser origins, protect cookie-based refresh requests against cross-site submission and apply request limits to login, reservations and scanning. Keep signing keys outside the repository. Exclude passwords, access tokens and QR payloads from diagnostics.

### Extensions after the MVP

|Feature|Design question to settle before building|
|---|---|
|FIFO waiting list|How long does the first eligible customer have to accept a released group? Reserve it through the same transaction and advance on expiry.|
|Virtual waiting room|How many users can enter checkout safely? Use measured capacity to set admission limits and expire unused passes.|
|Shared real-time delivery|How will multiple API instances see every commit? Consider a transactional outbox and shared broker with versioned messages.|
|Analytics and notifications|Which events should trigger email? Send only after commit and deduplicate by booking and notification type.|

### Technical references

[[1] MySQL 8.4 • InnoDB locking reads](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)

[[2] MySQL 8.4 • Minimising and handling deadlocks](https://dev.mysql.com/doc/refman/8.4/en/innodb-deadlocks-handling.html)

[[3] SQLAlchemy • Transactions and connection management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html)

[[4] FastAPI • WebSocket connections and multiple clients](https://fastapi.tiangolo.com/advanced/websockets/)

[[5] FastAPI • Password hashing and JWT authentication](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)