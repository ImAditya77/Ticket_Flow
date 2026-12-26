# TicketFlow

Phase 4 adds event discovery, venue layouts, staff publishing and a seat-selection preview. Seat holds, checkout and ticket sales are planned for later phases.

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

Browse without signing in. Filter by search text, city, category, venue-local date and maximum price in rupees. Open a concert and select A10 and A11 with a pointer or the keyboard. The subtotal is ₹5,000 before fees. Seat selections are local previews and clear on reload.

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

## Docker Compose alternative

With Docker Desktop running Linux containers, use the existing `.env` or copy `.env.example` to `.env` and replace both passwords and JWT_SECRET with distinct random values (see below). Stop native web and API processes first. Compose uses a separate MySQL volume and an internal database port.

```powershell
docker compose up --build
```

Use `docker compose down` to stop the stack and keep the database volume.

## Account configuration

The native initializer generates JWT_SECRET for new installations. For older environments, generate a key with `python -c "import secrets; print(secrets.token_hex(32))"` and set JWT_SECRET in the ignored root `.env` before starting the API. Never commit the generated value. Run the database upgrade before using accounts.

Use the exact WEB_ORIGIN (default `http://127.0.0.1:5173`) in your browser. Login, refresh and logout require a matching Origin header. For HTTPS deployments set WEB_ORIGIN to the HTTPS site origin, which also enables the Secure cookie flag. Keep the frontend and API on the same origin through the proxy.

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

With Compose, use these commands from a second terminal instead.

```powershell
docker compose run --rm api python -m alembic upgrade head
docker compose run --rm api python -m app.seed
```

The seed creates one admin, one organiser and two customers. Each account gets an independent random password unless you set `TICKETFLOW_DEMO_PASSWORD` before the first seed. Only Argon2 hashes are saved. Running the seed again leaves existing demo events and credentials unchanged.

The two concerts share 24 physical seats at Gomti Demo Hall in Lucknow. Each show has its own Gold and Silver inventory, including blocked seat B12. A10 is available separately for both shows. Prices use integer paise and database timestamps use UTC.

The schema is defined in `backend/app/models.py`. Generate changes from the backend directory with `.venv/Scripts/python.exe -m alembic revision --autogenerate -m "describe_change"` and review the migration, including check constraints, before applying it.

## Verification

- [API documentation](http://127.0.0.1:8000/docs) lists the endpoints.
- `GET /api/health` checks the API process. `GET /api/ready` runs a MySQL query and returns HTTP 503 if the database is unavailable.
- Vite proxies `/api` to FastAPI during development. A production build needs a reverse proxy for the same path.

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
