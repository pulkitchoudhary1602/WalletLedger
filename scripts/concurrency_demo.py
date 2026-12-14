"""Send simultaneous transfers and check the books afterwards.

Scenario 1: one sender, several receivers, and money for only one transfer.
Scenario 2: two funded accounts sending to each other at the same time.

Run from the project root:

    python -m scripts.concurrency_demo [base_url]

The server must use the same database as app/config.py. The accounts and
transfers created here are committed and stay in that database.
"""

import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx2
from sqlalchemy import case, func, select

from app.db import SessionLocal
from app.models import Account, LedgerEntry

REQUESTS = 50


def post(client: httpx2.Client, path: str, body: dict) -> dict:
    response = client.post(path, json=body)
    response.raise_for_status()
    return response.json()


def create_account(client: httpx2.Client, name: str, deposit_paise: int = 0) -> int:
    account_id = post(client, "/accounts", {"name": name})["id"]
    if deposit_paise:
        body = {"amount_paise": deposit_paise}
        post(client, f"/accounts/{account_id}/deposits", body)
    return account_id


def send_transfers(
    client: httpx2.Client, pairs: list[tuple[int, int]], amount_paise: int
) -> Counter:
    """Send one transfer per (from, to) pair, all at once, and count the outcomes."""
    barrier = Barrier(len(pairs))

    def send(pair: tuple[int, int]) -> str:
        body = {
            "from_account_id": pair[0],
            "to_account_id": pair[1],
            "amount_paise": amount_paise,
        }
        barrier.wait()  # hold every thread until all are ready
        try:
            return f"HTTP {client.post('/transfers', json=body).status_code}"
        except httpx2.HTTPError as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(len(pairs)) as pool:
        # Warm up with simultaneous reads, so connections are already open. On a
        # cold server the first transfer often commits before the others start,
        # which hides concurrency bugs.
        list(pool.map(lambda pair: client.get(f"/accounts/{pair[0]}"), pairs))
        return Counter(pool.map(send, pairs))


def read_balances(account_ids: list[int]) -> dict[int, tuple[int, int]]:
    """Return {account_id: (stored balance, balance computed from the ledger)}."""
    signed_amount = case(
        (LedgerEntry.direction == "credit", LedgerEntry.amount_paise),
        else_=-LedgerEntry.amount_paise,
    )
    query = (
        select(
            Account.id,
            Account.balance_paise,
            func.coalesce(func.sum(signed_amount), 0),
        )
        .outerjoin(LedgerEntry, LedgerEntry.account_id == Account.id)
        .where(Account.id.in_(account_ids))
        .group_by(Account.id)
    )
    with SessionLocal() as session:
        rows = session.execute(query).all()
    return {id_: (stored, int(ledger)) for id_, stored, ledger in rows}


def report(outcomes: Counter, groups: dict[str, list[int]], expected: int) -> bool:
    """Print the results. Pass if `expected` transfers succeeded and the books match."""
    balances = read_balances([id_ for ids in groups.values() for id_ in ids])
    succeeded = outcomes["HTTP 201"]
    failures = {name: n for name, n in outcomes.items() if name != "HTTP 201"}
    server_errors = sum(n for name, n in outcomes.items() if name.startswith("HTTP 5"))
    mismatched = sum(stored != ledger for stored, ledger in balances.values())

    print(f"  Succeeded:             {succeeded} (expected {expected})")
    print(f"  Failed:                {sum(failures.values())} {failures or ''}")
    # The service does not retry, so a deadlock would be counted here as HTTP 500.
    print(f"  5xx errors:            {server_errors}")
    for label, ids in groups.items():
        stored = sum(balances[id_][0] for id_ in ids)
        ledger = sum(balances[id_][1] for id_ in ids)
        print(f"  {label + ' balance:':<22} stored {stored}, ledger {ledger}")
    print(f"  Accounts not matching: {mismatched} of {len(balances)}")

    passed = succeeded == expected and server_errors == 0 and mismatched == 0
    print(f"  {'PASS' if passed else 'FAIL'}")
    return passed


def overspend(client: httpx2.Client) -> bool:
    print(f"Scenario 1: {REQUESTS} transfers of 8000 paise from a balance of 10000")
    sender = create_account(client, "demo sender", deposit_paise=10_000)
    receivers = [create_account(client, f"demo receiver {n}") for n in range(1, 6)]
    pairs = [(sender, receivers[i % len(receivers)]) for i in range(REQUESTS)]
    outcomes = send_transfers(client, pairs, amount_paise=8_000)
    return report(outcomes, {"Sender": [sender], "Receivers": receivers}, expected=1)


def both_directions(client: httpx2.Client) -> bool:
    print(f"Scenario 2: {REQUESTS} transfers of 100 paise between A and B, half each way")
    # Each account can afford all of its transfers, so every one must succeed.
    a = create_account(client, "demo A", deposit_paise=10_000)
    b = create_account(client, "demo B", deposit_paise=10_000)
    pairs = [(a, b) if i % 2 else (b, a) for i in range(REQUESTS)]
    outcomes = send_transfers(client, pairs, amount_paise=100)
    return report(outcomes, {"A": [a], "B": [b]}, expected=REQUESTS)


def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    with httpx2.Client(base_url=base_url, timeout=60) as client:
        results = [overspend(client), both_directions(client)]
    print("PASS" if all(results) else "FAIL")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
