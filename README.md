# WalletLedger

FastAPI and PostgreSQL 16 service. So far it has a health endpoint, the database
models and the first Alembic migration.

## Requirements

- Windows with PowerShell
- Python 3.13
- Docker Desktop, running

## Setup

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks the activation script, allow scripts for the current
window and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

## Run

Run these from the project root with the virtual environment active.

```powershell
docker compose up -d --wait    # start PostgreSQL and wait until it is healthy
alembic upgrade head           # apply migrations
uvicorn app.main:app --reload  # start the API; Ctrl+C stops it
```

Check the API from a second window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Interactive API docs are at http://127.0.0.1:8000/docs.

## Test

```powershell
pytest
```

The model tests need the database running with migrations applied. They roll back
their data. The health test does not need the database.

## Database

PostgreSQL listens on `127.0.0.1:5435`, not the usual 5432, to avoid clashing
with other local databases.

`DATABASE_URL` overrides the default connection. The default, in
`app/config.py`, is for local development only and matches
`docker-compose.yml`. The app does not load `.env` files, so set the variable
in your shell. Keep the `postgresql+psycopg://` prefix, which selects
psycopg 3:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@host:5432/dbname"
```

```powershell
alembic current         # show the applied migration
docker compose down     # stop the database and keep its data
docker compose down -v  # stop the database and DELETE its data
```
