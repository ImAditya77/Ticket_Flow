# TicketFlow

TicketFlow lets customers reserve seats and download tickets, and lets organisers check guests in. Payments and reversals are simulated. Follow the [Phase 10 demo guide](DEMO.md) to verify cancellation, resale and single-use entry.

## Native Windows setup

Use Python 3.13, Node.js 22.18 or later in the 22.x series, and MySQL 8.4 with `mysqld` on PATH. From the repository root in PowerShell, run once on a fresh checkout.

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
backend/.venv/Scripts/python.exe scripts/init-local.py
```

The initializer generates random local passwords in `.env` and creates an isolated data directory under `.local/mysql`. It leaves the installed MySQL service alone. Keep the generated passwords with that database. Changing the file alone cannot rotate database passwords.

Start each command in a separate terminal from the repository root. Wait for MySQL to be ready before opening the page.

```powershell
mysqld --no-defaults "--datadir=$PWD\.local\mysql" --port=3307 --bind-address=127.0.0.1 --mysqlx=OFF --console
```

```powershell
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload
```

```powershell
npm.cmd run dev --prefix frontend -- --host 127.0.0.1
```

After running the database setup below, open [TicketFlow](http://127.0.0.1:5173) to explore events, [My account](http://127.0.0.1:5173/account) for registration and sign-in, or [system status](http://127.0.0.1:5173/status) to check all three services. Use Ctrl+C in each terminal to stop. Restart with the same three commands.

## Event discovery and publishing

Browse without signing in. Filter by search text, city, category, venue-local date and maximum price in rupees. Sign in as a customer and select A10 and A11 with a pointer or the keyboard. The example subtotal is ₹5,000 plus a flat ₹100 booking fee. Choose **Hold for 5 minutes**. The countdown and quoted prices come from the server. Refresh the same tab to restore the hold, or choose **Release seats** to free the group immediately. Closing the tab leaves the hold in place until expiry.

For native Windows development, create separate staff accounts with unused email addresses. These commands prompt for passwords without putting them in shell history. They leave the original seed accounts alone.

```powershell
Push-Location backend
.venv/Scripts/python.exe -m app.create_staff ORGANISER organiser@example.com
.venv/Scripts/python.exe -m app.create_staff ADMIN admin@example.com
Pop-Location
```

1. Sign in as the organiser and open [Manage events](http://127.0.0.1:5173/manage). Choose an existing venue or create rows, sections and aisle breaks.
2. Create a draft using your browser's local time. Set prices and tiers, block any unavailable seats, save and submit for review.
3. Sign in separately as the admin. Review capacity and pricing, enter a reason, then publish or return the draft for changes.
4. Published future events appear on the homepage. The public seat map closes at the sales cutoff. The two seeded concerts are dated relative to the first seed run and eventually leave the catalogue.

## Reservation lifecycle

The API uses the public event code and the inventory IDs from the seat map. POST `/api/reservations` accepts `event_id` and `event_seat_ids` with a customer bearer token and a unique `Idempotency-Key`. Repeat the same key and seat set after a lost response. GET and DELETE `/api/reservations/{code}` check ownership. Each group has a single deadline. The MVP accepts up to 100 seats per request and 15 hold attempts per customer per minute.

The transaction locks the event for shared access and each requested inventory row in ascending primary key order. A conflict rolls the entire group back with HTTP 409. A reservation stores prices in integer paise and releases the database locks on commit. The API starts an expiry task that checks up to 100 overdue groups every five seconds. A request encountering a stale hold also performs guarded group cleanup before retrying. New holds require a full five minutes before the sales cutoff.

## Docker Compose alternative

With Docker Desktop running Linux containers, use the existing `.env` or copy `.env.example` to `.env` and replace both passwords and JWT_SECRET with distinct random values (see below). Stop native web and API processes first. Compose uses a separate MySQL volume and an internal database port.

```powershell
docker compose up --build --wait
```

Compose waits for MySQL, runs Alembic in a one-shot migration container, then waits for API readiness before starting Nginx. The web image serves the compiled React application on [port 5173](http://127.0.0.1:5173), including direct page links and the API and WebSocket proxies. Ports remain bound to loopback. Use `docker compose down` to stop the stack and keep the database volume.

## Railway portfolio deployment

The root Dockerfile bundles the React build with a single FastAPI worker. Deploy it with a separate private MySQL 8.4 service and persistent storage mounted at `/var/lib/mysql`. Keep the database off the public network. Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER` and `MYSQL_PASSWORD` on the app using the private hostname and an application account. Use a fresh random `JWT_SECRET` of at least 32 bytes. Set `WEB_ORIGIN` to the exact public HTTPS origin, route to `PORT=8080` and check `/api/ready`.

Startup waits for MySQL, migrates and seeds two synthetic events once. Leave `TICKETFLOW_DEMO_PASSWORD` unset to keep seed accounts inaccessible. Use synthetic data and simulated checkout only. Enable sleep on both services. The single expiry worker checks existing holds on startup and stops querying once none remain. Cold starts may take longer than a normal page load.

## Account configuration

The native initializer generates JWT_SECRET for new installations. For older environments, generate a key with `python -c "import secrets; print(secrets.token_hex(32))"` and set JWT_SECRET in the ignored root `.env` before starting the API. Never commit the generated value. Run the database upgrade before using accounts.

Use the exact WEB_ORIGIN (default `http://127.0.0.1:5173`) in your browser. Login, refresh and logout require a matching Origin header. For HTTPS deployments set WEB_ORIGIN to the HTTPS site origin, which also enables the Secure cookie flag. Keep the frontend and API on the same origin through the proxy.

Use [Sign up](http://127.0.0.1:5173/account?mode=signup) for a new customer account. The web form calls `POST /api/auth/signup` to create the account and session together. The original `POST /api/auth/register` still creates a customer without signing in. Sign in with an existing email and password at [My account](http://127.0.0.1:5173/account). Choose **Edit profile** to update your name, phone, city, short bio and favourite categories. City and category shortcuts appear on the Explore page. Use synthetic details in the demo.

Registration creates customers only. The account page keeps the 15-minute bearer token in memory. A seven-day HttpOnly cookie rotates on refresh, including page reload. Sign-out revokes the session. The API checks current account status and role in MySQL. Staff routes enforce roles and event ownership. The development rate limiter is process-local and counts attempts by direct client address, which can be shared behind a proxy.

## Database setup

Run once after MySQL starts. Repeat the upgrade after pulling new migrations. The seed command is optional and intended only for development.

```powershell
Push-Location backend
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m app.seed
.venv/Scripts/python.exe -m alembic check
Pop-Location
```

Compose applies migrations on startup. To add optional demo data after startup, run the following once.

```powershell
docker compose exec api python -m app.seed
```

The seed creates one admin, one organiser and two customers. Each account gets an independent random password unless you set `TICKETFLOW_DEMO_PASSWORD` before the first seed. Only Argon2 hashes are saved. Running the seed again leaves existing demo events and credentials unchanged.

The two concerts share 24 physical seats at Gomti Demo Hall in Lucknow. Each show has its own Gold and Silver inventory, including blocked seat B12. A10 is available separately for both shows. Prices use integer paise and database timestamps use UTC.

The schema is defined in `backend/app/models.py`. Generate changes from the backend directory with `.venv/Scripts/python.exe -m alembic revision --autogenerate -m "describe_change"` and review the migration, including check constraints, before applying it.

## Simulated checkout

Run `backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt` after upgrading and restart the API and frontend. Phase 7 uses the existing MySQL schema. The reservation state for a converted hold is `CONFIRMED`.

Sign in as a customer and hold A10 and A11. Check the quoted ₹5,100 total. **Simulate failure** records a failed attempt while the timer keeps running. **Simulate payment** confirms all held seats together. No card details or real payments are involved. **Check payment result** reuses the original request if a response is lost. A deliberate new attempt uses a fresh key.

Open [My bookings](http://127.0.0.1:5173/bookings) to view a QR or download a separate PDF for each seat. The server recreates each credential from the random ticket ID and a domain-specific HMAC using JWT_SECRET. Keep that secret stable for this demo. Rotating it invalidates reprints of existing credentials. Ticket rendering runs separately from payment so a failed download can be retried safely.

## Cancellation and entry

After upgrading, run `npm.cmd ci --prefix frontend` and restart the API and frontend. Phase 8 uses the existing tables. The browser loads jsQR when decoding an image or camera frame.

In [My bookings](http://127.0.0.1:5173/bookings), choose **Cancel booking** and confirm to release every seat. Cancellation is available before the event starts while all tickets are unused. The transaction voids all codes, reverses the simulated payment and broadcasts availability. The cancelled booking stays in history. Previously saved PDFs cannot admit anyone after cancellation.

As the event organiser or an admin, open [Manage events](http://127.0.0.1:5173/manage) and select **Sales & entry** on a published event. Refresh totals to see current sales, booking fees, occupancy and admissions. Cancelled bookings are excluded and blocked seats do not count toward capacity.

For a local demo, use an event starting in one hour with sales still open. The demo entry window opens two hours before the start and closes four hours after it. Use **Start camera** and **Scan ticket**, select a clear image of one QR, or scan into the handheld reader field. Camera access needs browser permission and a secure context such as localhost or HTTPS. Only the decoded credential and event ID go to the API. The server limits each staff account to 120 validation attempts per minute.

Admit a guest only when the server confirms **Admit one**. A duplicate scan, a void ticket, another event's code or a network error must never grant entry. If a response is lost, check staff records before retrying because the first request may already have marked the ticket used.

## Live seat updates

Run one API worker because subscriptions are held in memory.

Open the same published event in two browser windows. Select A10 and A11 in one window, then hold A10 from the other. Both maps should disable A10 and the first window should retain A11. Disconnect the first window, release the hold in the second and reconnect the first. Once **Live updates on** returns, A10 should be available again.

The browser subscribes at `/ws/events/{event_id}` before fetching the map. Each committed update carries only the public event code and the changed seat IDs, statuses and versions. Reservation responses establish ownership. The map ignores stale versions and refreshes on reconnect, on window focus and every 30 seconds.

## Verification

### Integration checks

With the native project MySQL instance running on port 3307, run `backend/.venv/Scripts/python.exe scripts/check-local.py` from the repository root. It uses the local administrator account to create a unique temporary schema, runs migrations and checks for drift, seeds twice, runs the backend suite and both contention rounds, then removes its temporary grants and schema. Logs, JUnit results and race reports stay under `.local/checks/`. The regular development and test schemas are untouched.

Add `--demo` to include a booking, cancellation, resale and gate check through temporary Vite and FastAPI servers. This requires the frontend dependencies from the Windows setup.

GitHub Actions runs on pull requests, pushes to main and branches under `phase-9/` or `phase-10/`, and manual dispatch. Each runner builds the API and web images, runs frontend tests during the build, starts Compose with fresh MySQL credentials and checks migrations and seed replay. It exercises the same demo through Nginx, then runs the backend suite and contention checks. Download the integration artifact from the workflow run for build and service logs, test results and race measurements. Artifacts expire after 14 days. CI neither publishes images nor deploys services.

- [API documentation](http://127.0.0.1:8000/docs) lists the endpoints.
- `GET /api/health` checks the API process. `GET /api/ready` runs a MySQL query and returns HTTP 503 if the database is unavailable.
- Vite proxies `/api` and `/ws` to FastAPI during development. Configure both paths in production and enable WebSocket upgrades on `/ws`.

```powershell
Push-Location backend
.venv/Scripts/python.exe -m pytest -q
Pop-Location
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
```

The schema integration tests require a separate database whose name ends in `_test`. The local development instance has a migrated and seeded `ticketflow_phase2_test` database. On another machine, create a dedicated test database and grant the application user access first. Run in a fresh PowerShell terminal from the repository root.

```powershell
Push-Location backend
$env:MYSQL_DATABASE = "ticketflow_phase2_test"
try {
    .venv/Scripts/python.exe -m alembic upgrade head
    .venv/Scripts/python.exe -m app.seed
    .venv/Scripts/python.exe -m pytest -q
} finally {
    Remove-Item Env:MYSQL_DATABASE
    Pop-Location
}
```

### 100-customer experiment

Run the following from the project root with the seeded, disposable MySQL test database available. The harness creates temporary customers and authenticated sessions, runs a single Uvicorn worker on loopback and releases 100 HTTP requests from a shared barrier. Each round uses fresh inventory. It checks the allocation and winning owner in MySQL before removing the fixtures. Use a dedicated test schema because the normal expiry worker is enabled.

```powershell
Push-Location backend
$env:MYSQL_DATABASE = "ticketflow_phase2_test"
try {
    .venv/Scripts/python.exe -m tests.race
} finally {
    Remove-Item Env:MYSQL_DATABASE
    Pop-Location
}
```

Both rounds on [the measured revision](backend/reports/race-20261226-190718.json) returned one HTTP 201 and 99 HTTP 409 seat conflicts. MySQL contained one active hold per round. These local contention checks do not measure production throughput. The report includes the revision, settings, launch spread and individual request latencies. The expiry tests advance stored timestamps or inject the exact deadline. The checkout suite verifies that confirmation at the exact deadline releases the seats without recording a payment or issuing tickets.
