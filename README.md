# WalletLedger

FastAPI and PostgreSQL 16 service. It has user accounts, deposits and
transfers, recorded as double-entry ledger entries. All amounts are integer paise.

Transfers are safe under concurrent requests: each one locks both account rows, in
ascending id order, before it checks funds and updates balances.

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

## Endpoints

| Endpoint | Body | Purpose |
|---|---|---|
| `POST /accounts` | `name` | Create a user account |
| `GET /accounts/{id}` | | Show id, name and balance |
| `GET /accounts/{id}/statement` | | List ledger entries with a running balance |
| `POST /accounts/{id}/deposits` | `amount_paise` | Deposit from one of the external system accounts |
| `GET /reconciliation` | | Check that balances, transfers and ledger agree |
| `POST /transfers` | `from_account_id`, `to_account_id`, `amount_paise` | Move money between user accounts |

Deposits and transfers require an `Idempotency-Key` header of 1-255 characters.
Use a new key, such as a UUID, for each new operation, and the same key to retry it.

Each key belongs to an account: the sender for a transfer, the wallet for a
deposit. "Same key" below means the same key string for the same account; two
accounts can use the same string without affecting each other.

- Same key, same request: returns the original response without moving money again.
- Same key, different request (another amount, account or endpoint): rejected with 422.
- A failed request does not use up its key, so it can be retried with the same one.
- Keys are deleted after 24 hours by a cleanup script (see below). After that, the
  same key counts as new and moves money again.

Scoping keys per account only prevents accidental collisions between accounts
that happen to pick the same key. It is not security: the API has no
authentication, so anyone can name any account in a request. Clients should
still use a random UUID for every new operation.

```powershell
$headers = @{ "Idempotency-Key" = [guid]::NewGuid().ToString() }
Invoke-RestMethod http://127.0.0.1:8000/accounts/2/deposits -Method Post `
  -Headers $headers -ContentType "application/json" -Body '{"amount_paise": 500}'
```

### External accounts

Deposits come from ten system accounts, `external` and `external-2` to
`external-10`. Each deposit takes one of them at random, so deposits into
different wallets do not all queue for the lock on a single account. The list is
read from the database on every deposit, by account type and name. System
accounts can go negative, and cannot receive deposits or transfers. All
balances together, system accounts included, always sum to 0.

For measurements only, start the server with `WALLETLEDGER_SINGLE_EXTERNAL=1` to
make every deposit use `external`.

### Statements

`GET /accounts/{id}/statement?limit=50&after_id=<entry id>` lists an account's
ledger entries, oldest first. It works for user and system accounts.

- `limit`: 1-200, default 50.
- `after_id`: return only entries with a larger id. To get the next page, pass
  the previous response's `next_after_id`, which is `null` on the last page.

Each entry has `id`, `transfer_id`, `direction`, `amount_paise`, `created_at`,
`counterparty_account_id` and `balance_after_paise`, the account's balance just
after that entry. The response also has the account's current `balance_paise`,
read in the same query as the entries.

Each ledger entry stores `balance_after_paise` when it is written, while both
accounts are locked. A page therefore reads only its own rows, however long the
account's history is.

### Reconciliation

`GET /reconciliation` returns `{"ok": ..., "checks": [...], "problems": [...]}`.
All checks run in one read-only REPEATABLE READ transaction, so they see one
consistent snapshot:

| Check | Fails when |
|---|---|
| `ledger_balanced` | Total debits differ from total credits |
| `balances_sum_to_zero` | All account balances together are not 0 |
| `transfer_entries` | A transfer lacks exactly one debit from its source and one credit to its destination, both for its amount |
| `account_balance` | An account's stored balance differs from its credits minus debits |
| `entry_running_balance` | An entry's `balance_after_paise` is not the previous entry's (0 for the first) plus or minus its amount, or an account's last entry differs from its balance. Reports entry ids; one wrong value also flags the entry after it |
| `no_negative_user_balance` | A user account is below 0 |
| `idempotency_key_transfer` | An idempotency key points to a missing transfer |

Each problem names its check, the total number of failures and up to 100 ids
(`owner:key` for the last check). The same checks run without the server:

```powershell
python -m scripts.reconcile  # prints the report; exits with 1 if not ok
```

### Retries

Deposits and transfers are retried up to 3 times, with a short random pause
between attempts, when PostgreSQL reports that the transaction lost a race:

- `deadlock_detected` (40P01) or `serialization_failure` (40001).
- The idempotency key was deleted by the cleanup script between being found
  and being read back.

Each attempt rolls back and repeats the whole operation, from claiming the key
to the commit, never a single statement. Nothing else is retried: insufficient
funds, validation errors, unknown accounts and constraint violations would fail
the same way again. Each retry is logged as a warning. If all 3 attempts fail,
the API returns 503 with `Retry-After: 1`, and nothing is written. The client can
safely retry with the same key.

With the current locking, retries should be rare.

### Connections and threads

FastAPI runs sync endpoints on a pool of 40 worker threads. SQLAlchemy's default
pool allows 15 database connections per server process (5 kept open plus 10
extra), and a request waits up to 30 seconds for one. PostgreSQL's limit is 100
connections. When more requests arrive than there are threads and connections,
they queue and complete.

That works because each endpoint opens its session with `with` and closes it
before returning, so the connection is free before the response is validated.
Do not hand endpoints a session from a `yield` dependency instead. Such a
session stays open until the response has been sent, and FastAPI validates a
sync endpoint's response in a worker thread. Under load, every thread then
waits for a connection while every connection waits for a thread, until requests
fail after 30 seconds. `tests/test_pool_starvation.py` checks this.

## Idempotency key cleanup

Every deposit and transfer stores its key, so the table grows forever unless old
keys are deleted. The retention window is how long a client can safely retry: a
retry within the window returns the original response, but after the key is
deleted the same key is treated as a new request and moves money again. Clients
must therefore not retry requests older than the window. Transfers and ledger
entries are never deleted, so reconciliation is not affected.

```powershell
python -m scripts.cleanup_idempotency_keys             # delete keys older than 24 hours
python -m scripts.cleanup_idempotency_keys --hours 48  # keep 48 hours instead (at least 1)
python -m scripts.cleanup_idempotency_keys --dry-run   # only print how many would go
```

It deletes in batches of 1000, committing after each one, and measures age by
the database clock. Running it once an hour keeps each run small.

To schedule it on Windows with Task Scheduler, replace `C:\path\to\WalletLedger`
with the project folder:

```powershell
schtasks /Create /TN "WalletLedger key cleanup" /SC HOURLY /TR "cmd /c cd /d C:\path\to\WalletLedger && .venv\Scripts\python.exe -m scripts.cleanup_idempotency_keys"
```

On Linux, add a line like this with `crontab -e`:

```
0 * * * * cd /path/to/WalletLedger && .venv/bin/python -m scripts.cleanup_idempotency_keys
```

A scheduled task does not see variables set in your shell. If you use
`DATABASE_URL`, set it for the task too, for example as a system environment
variable on Windows, or on the crontab line before the command.

## Test

```powershell
pytest
```

All tests except the health test need the database running with migrations
applied. They roll back their data.

## Concurrency demo

With the server running, the demo sends simultaneous requests in five scenarios:

1. **Overspend:** one account sends to several receivers but can afford only one
   transfer. PASS needs exactly 1 success and balances that match the ledger.
2. **Both directions:** two funded accounts send to each other, which would
   deadlock if rows were locked in an inconsistent order. PASS needs every
   transfer to succeed and balances that match the ledger.
3. **Same key:** one transfer is sent 50 times with the same `Idempotency-Key`.
   PASS needs exactly 1 transfer, identical responses and balances that match the
   ledger.
4. **Many deposits:** 200 simultaneous deposits into 200 different wallets. PASS
   needs every deposit to succeed and balances that match the ledger. It prints
   how many external accounts were used and how long the deposits took.
5. **Key per account:** one key string is sent 50 times by one account and once
   by each of 50 other accounts, all at once. PASS needs exactly 1 transfer and
   identical responses for the repeated account, 1 transfer for each of the
   others, and balances that match the ledger.

Finally it calls `GET /reconciliation`, which must report ok for the whole
database.

```powershell
python -m scripts.concurrency_demo  # optional argument: base URL of the server
```

It ends with an overall PASS or FAIL. The result depends on timing, so run it
several times rather than trusting a single PASS. The server and the script must
use the same `DATABASE_URL`. The demo accounts and transfers stay in the database.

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
