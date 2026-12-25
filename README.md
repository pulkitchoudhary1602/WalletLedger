# WalletLedger

FastAPI and PostgreSQL 16 service. It has user accounts, deposits and
transfers, recorded as double-entry ledger entries. All amounts are integer paise.
A browser console for the API lives in `frontend/` (see [Frontend](#frontend)).

Transfers are safe under concurrent requests: each one locks both account rows, in
ascending id order, before it checks funds and updates balances. The
[Design notes](#design-notes) at the end explain why the code works this way.

## Requirements

- Windows with PowerShell
- Python 3.13
- Docker Desktop, running
- Node.js 24 and npm, only for the frontend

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
| `GET /accounts` | | List user accounts by id, a page at a time |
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

### Account list

`GET /accounts?limit=50&after_id=<id>` returns user accounts (never the system
accounts) in ascending id order, with id, name and balance. `limit` is 1-200,
default 50. It uses keyset pagination like the statement: pass the response's
`next_after_id` as `after_id` to get the next page; it is `null` on the last page.

```json
{"accounts": [{"id": 11, "name": "Asha", "balance_paise": 250075}], "next_after_id": null}
```

### Browser access (CORS)

Browsers may call the API only from the origins in `WALLETLEDGER_CORS_ORIGINS`,
a comma-separated list. The default is `http://localhost:5173`, the frontend's
development server. Set it in the shell that starts the API, for example for a
deployed frontend:

```powershell
$env:WALLETLEDGER_CORS_ORIGINS = "http://localhost:5173,https://wallet-demo.example.com"
uvicorn app.main:app
```

Origins must match exactly: scheme, host and port, with no trailing slash. The
API allows `GET` and `POST`, the `Content-Type` and `Idempotency-Key` request
headers, and lets the browser read the `Retry-After` response header. It allows
no credentials: there are no cookies or logins to send.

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
between attempts, when the transaction lost a race with another one:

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

## Frontend

`frontend/` is a demo console for the API, built with Vite, React, TypeScript,
Tailwind CSS and Motion. It has three views: wallets, a wallet's page (balance,
deposit, send, statement) and the audit (`GET /reconciliation`). It formats and
parses money as integer paise with string arithmetic only, never floats.

It also shows idempotency at work. Each payment attempt gets a key from
`crypto.randomUUID()` before its first request. After a network error, a
15-second timeout or a 503, the Retry button resends the same request with the
same key, after `Retry-After` seconds if the server sent it. "Request details"
under each payment shows the key, status and response, and can send the same
request again to show the identical stored response. "Simulate a lost reply"
sends the payment but discards the server's answer, so you can retry it and see
that the money moved only once.

It is a demo without authentication: anyone who can open it can see every
wallet and move money between them. Use play money only.

### Run in development

Start the database and the API as in [Run](#run), then in a second window:

```powershell
cd frontend
npm install      # first time only
npm run dev      # http://localhost:5173 ; Ctrl+C stops it
```

In development the page calls `/api/...`, and the Vite server forwards those
requests to `http://127.0.0.1:8000` (see `frontend/vite.config.ts`), so no
`.env` file and no CORS setting are needed.

### Build a static site

`VITE_API_URL` is the API's base URL. Vite reads it when building and writes it
into the JavaScript files, so set it in the shell before `npm run build`:

```powershell
cd frontend
$env:VITE_API_URL = "https://api.example.com"
npm run build    # writes frontend/dist
npm run preview  # optional: serve dist at http://localhost:4173
```

Without `VITE_API_URL` the build calls `/api` on its own host, which only works
behind a proxy that forwards `/api` to the API. Changing the URL needs a new
build. Add the site's origin to `WALLETLEDGER_CORS_ORIGINS` on the API (see
[Browser access](#browser-access-cors)), for example
`http://localhost:4173` for `npm run preview`.

`dist` can be served by any static host. The app uses normal paths such as
`/wallets/12`, so configure the host to answer unknown paths with `index.html`;
otherwise reloading such a page gives the host's 404.

## Idempotency key cleanup

Every successful deposit and transfer stores its key, so the table grows forever
unless old keys are deleted. The retention window is how long a client can safely retry: a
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

All tests except the health and CORS tests need the database running with
migrations applied. They leave no data behind: most run inside a transaction that is rolled
back, and the pool test only reads.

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

## Design notes

Figures marked "measured during development" come from demo runs during
development; they are not re-run automatically.

### 1. Money is integer paise

Amounts are whole paise (₹1 = 100 paise) in `BIGINT` columns. Floats cannot
store most decimal fractions exactly: in Python, `0.1 + 0.2` is
`0.30000000000000004`. In paise, ₹0.10 + ₹0.20 is `10 + 20 = 30`, exactly. The
API rejects `10.5` and `"100"` rather than converting them, and caps a transfer
at 1,000,000,000 paise (₹1 crore).

### 2. Double-entry ledger

Each money movement is one `transfers` row plus two `ledger_entries` rows: a
**debit** (money out) from the sender and a **credit** (money in) to the
receiver, for the same amount. A trigger rejects every `UPDATE`, `DELETE` and
`TRUNCATE` on `ledger_entries`, so entries are append-only. A mistake is fixed
by a new transfer in the opposite direction, which keeps both in the history.

Deposits come from **system accounts** (`external` to `external-10`), which
stand for money outside the system and may go negative. A 500-paise deposit
debits `external-3` (now -500) and credits the wallet (now +500). Every transfer
adds and subtracts the same amount, so all balances always sum to 0.

`accounts.balance_paise` and `ledger_entries.balance_after_paise` are **derived
data**: they could be recomputed from the entries and are stored for fast reads.
Reconciliation checks that they still agree with the ledger.

### 3. The lost update and row locks

A **lost update** is when two transactions read the same value, both compute a
new one, and the second write overwrites the first. The first version read
balances without locks: two 8000-paise transfers from a 10000-paise wallet could
both read 10000, both pass the funds check, and both write 2000. Of 50
simultaneous transfers, 4 succeeded instead of 1 (measured during development).

`_lock_accounts` now runs `SELECT ... FOR UPDATE` on both account rows. Any other
transaction that tries to lock or change a locked row waits until this one ends.
Plain reads do not wait; they see the last committed values. Afterwards 15 of
15 demo runs passed (measured during development).

- **Both rows**, because both balances are read, changed and written back.
- **Before reading balances**, so the funds check and the new balances use values
  that cannot change before the commit.
- **Ascending id order**, against deadlocks. A **deadlock** is two transactions
  each waiting for a lock the other holds: if A→B locked A then B while B→A
  locked B then A, each could hold one row and wait for the other until
  PostgreSQL cancels one. When both lock the lower id first, the second just
  waits. Without the ordering there were 135 deadlocks over 3 demo runs
  (measured during development).

### 4. Idempotency

An operation is **idempotent** if doing it twice has the same effect as once.
The risk is a lost reply: the server commits, the response never arrives, the
client sends again, and the money moves twice.

So the first step of the transaction claims the client's `Idempotency-Key` with
`INSERT ... ON CONFLICT DO NOTHING`, and the same transaction saves the response
and commits once. If another request holds the key uncommitted, PostgreSQL makes
the insert wait, then it either finds the key (a replay) or claims it. A key is
never committed without its transfer and response. A failed request, for
example 409, rolls the key back too, so it can be retried with the same key.
Checking for the key first and inserting it later failed 3 of 3 demo runs
(measured during development).

Each key stores a SHA-256 hash of the endpoint, account ids and amount: the
same key with a different request gets 422. A replay returns the stored status
and body, byte for byte, without touching balances. Keys older than 24 hours are
deleted by the cleanup script. After that, the same key moves money again.

Keys belong to the sender of a transfer or the wallet of a deposit, so two
accounts that pick the same key do not collide. That is not security: without
authentication, anyone can name any account.

### 5. Retries

`run_with_retry` makes up to 3 attempts with a random 10-50 ms pause (times the
attempt number). It retries only `deadlock_detected` (40P01),
`serialization_failure` (40001) and a key that vanished between claim and
read-back. A serialization failure only happens at stricter **isolation
levels** (rules for what a transaction sees of concurrent ones) than the
default READ COMMITTED that transfers use, so that one is a safety net.

It rolls back and repeats the whole transaction, because PostgreSQL undoes every
statement of a cancelled transaction: there is nothing to resume. After 3
failures the client gets 503 with `Retry-After: 1`. Retries do not replace lock
ordering: a retried transaction can deadlock again, and each retry costs time.

### 6. Reconciliation

`GET /reconciliation` runs the seven checks in the table above. It recomputes
from `ledger_entries`, the source of truth, and compares with the derived data.
It only reports and never repairs: a smoke alarm, not a sprinkler. A mismatch
means a bug, and an automatic fix could hide it. All checks run in one read-only
REPEATABLE READ transaction, so they see the same snapshot. A transfer
committing between two checks cannot cause a false alarm, and a check cannot
change data.

### 7. Scaling decisions

- **Ten external accounts.** Each deposit locks its external account. With one,
  all deposits would queue behind one lock, so each picks one of ten at random.
- **Stored `balance_after_paise` and keyset pagination.** Each entry stores its
  running balance, computed under the locks. A statement page is
  `WHERE account_id = ? AND id > after_id ORDER BY id LIMIT n + 1` on the
  `(account_id, id)` index, so it reads only that page. The extra row shows
  whether a next page exists. With `OFFSET`, the database would read and discard
  every skipped row. The old query summed the whole history for each page.
- **Pool starvation.** 300 simultaneous requests stalled with 15 pool
  connections and 40 worker threads (measured during development). Sessions
  stayed open until the response was sent, and FastAPI validates a sync
  endpoint's response in a worker thread. So 15 requests held connections while
  waiting for a thread, and all 40 threads waited for a connection. Endpoints now
  close their session with `with` before returning. `tests/test_pool_starvation.py`
  guards against a regression.

### 8. Subtle details worth knowing

- **Deferred foreign key.** `idempotency_keys.owner_account_id` references
  `accounts`. Checked at the claim, it would take a shared lock on the owner's
  row. Two requests could each hold that lock while waiting to upgrade to
  `FOR UPDATE` in `_lock_accounts`. As `DEFERRABLE INITIALLY DEFERRED` it is
  checked at commit, when this transaction already holds the row. Immediate: 269
  deadlocks over 2 demo runs; deferred: 0 (measured during development).
- **`populate_existing`.** `_require_user_account` may already have loaded the
  account. A session keeps one object per row and does not overwrite loaded
  values unless told to, so `populate_existing` makes the locked `SELECT`
  refresh the balance.
- **Tests in rolled-back transactions.** API tests run inside one outer
  transaction that is rolled back at the end. The app's sessions work inside it
  with savepoints, so `commit()` and a retry's rollback behave as in production,
  yet nothing is left behind. The pool test uses its own small pool and only
  reads.

### 9. Not handled

- **No authentication**: anyone can move money from any account, and keys
  protect nothing. Fix: authenticate clients and check that they own the sending
  account or wallet.
- **No reversal endpoint**: a wrong transfer cannot be undone through the API,
  and a deposit not at all, since transfers into system accounts are rejected.
  Fix: an endpoint that posts the opposite transfer for a transfer id.
- **One-process connection budget**: 15 connections per process against
  PostgreSQL's 100 allows at most 6 processes. Fix: a configurable pool size, or
  a pooler such as PgBouncer.
- **Cleanup race window**: a retry that arrives after its key was deleted (older
  than 24 hours, or just as cleanup runs) moves money again. Fix: keep keys
  longer than any client retries, and tell clients the limit.

### 10. Walk through one transfer

1. FastAPI validates the `TransferCreate` body and the 1-255 character
   `Idempotency-Key` header. Bad input gets 422 before the database is touched.
2. `create_transfer` opens `with new_session() as session`.
3. `services.transfer_between_users` calls `run_with_retry`, which calls
   `_transfer_once`.
4. `_hash_request` hashes the endpoint, ids and amount.
5. `_claim_key` inserts `(from_account_id, key)` with `ON CONFLICT DO NOTHING`.
   For an existing key with the same hash, the stored record is returned (go to
   step 11). A different hash gets 422.
6. `_require_user_account` checks both accounts: 404 if missing, 400 if system.
7. `_post_transfer` rejects the same account twice (400). Then `_lock_accounts`
   locks both rows with `SELECT ... FOR UPDATE`, lower id first.
8. The funds check runs on the locked balance: 409 if too low.
9. The transfer row is inserted, and the new balances and the debit and credit
   entries, each with `balance_after_paise`, are added to the session.
10. `_save_response_and_commit` stores the transfer id, status 201 and body on
    the key, and commits. The commit writes everything, checks the deferred
    foreign key and releases the locks. The record is then re-read as stored.
11. `stored_response` builds the response, the `with` block closes the session
    and frees its connection, and FastAPI sends 201.

A business error rolls everything back, key included, and returns its status
code. A deadlock or vanished key restarts from step 4.
