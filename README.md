# TicketFlow

Phase 2 adds the MySQL 8.4 schema, Alembic migrations and demo data. The React status page checks FastAPI and database connectivity. Sign-in and sales are planned for later phases.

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

Open [TicketFlow](http://127.0.0.1:5173) and check all three services. Use Ctrl+C in each terminal to stop. Restart with the same three commands.

## Docker Compose alternative

With Docker Desktop running Linux containers, use the existing `.env` or copy `.env.example` to `.env` and replace both passwords with distinct random alphanumeric values. Stop native web and API processes first. Compose uses a separate MySQL volume and an internal database port.

```powershell
docker compose up --build
```

Use `docker compose down` to stop the stack and keep the database volume.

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
