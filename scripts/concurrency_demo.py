"""Send simultaneous transfers and check the books afterwards.

Scenario 1: one sender, several receivers, and money for only one transfer.
Scenario 2: two funded accounts sending to each other at the same time.
Scenario 3: the same request repeated with one Idempotency-Key.
Scenario 4: many deposits into different wallets at once, timed.
Scenario 5: one key string used by one account many times and by many accounts once.
Finally, GET /reconciliation must report that the whole database is consistent.

Run from the project root:

    python -m scripts.concurrency_demo [base_url]

The server must use the same database as app/config.py. The accounts and
transfers created here are committed and stay in that database.
"""

import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx2
from sqlalchemy import case, func, select

from app.db import SessionLocal
from app.models import Account, LedgerEntry, Transfer

REQUESTS = 50
DEPOSITS = 200


def new_key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid4())}


def post(client: httpx2.Client, path: str, body: dict) -> dict:
    response = client.post(path, json=body, headers=new_key())
    response.raise_for_status()
    return response.json()


def create_account(client: httpx2.Client, name: str, deposit_paise: int = 0) -> int:
    account_id = post(client, "/accounts", {"name": name})["id"]
    if deposit_paise:
        body = {"amount_paise": deposit_paise}
        post(client, f"/accounts/{account_id}/deposits", body)
    return account_id


def send_at_once(
    client: httpx2.Client,
    requests: list[tuple[int, str, dict]],
    shared_key: dict[str, str] | None = None,
) -> tuple[list[tuple[str, str]], float]:
    """Send every (account to warm up, path, body) request at the same time.

    Each request gets a new key unless shared_key is given. Returns one
    (outcome, response body) per request, and the seconds the requests took.
    """
    barrier = Barrier(len(requests))

    def send(request: tuple[int, str, dict]) -> tuple[str, str]:
        _, path, body = request
        headers = shared_key or new_key()
        barrier.wait()  # hold every thread until all are ready
        try:
            response = client.post(path, json=body, headers=headers)
            return f"HTTP {response.status_code}", response.text
        except httpx2.HTTPError as exc:
            return type(exc).__name__, ""

    with ThreadPoolExecutor(len(requests)) as pool:
        # Warm up with simultaneous reads, so connections are already open. On a
        # cold server the first request often commits before the others start,
        # which hides concurrency bugs.
        list(pool.map(lambda request: client.get(f"/accounts/{request[0]}"), requests))
        start = time.perf_counter()
        responses = list(pool.map(send, requests))
        return responses, time.perf_counter() - start


def send_transfers(
    client: httpx2.Client,
    pairs: list[tuple[int, int]],
    amount_paise: int,
    shared_key: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Send one transfer per (from, to) pair, all at once."""
    requests = [
        (
            sender,
            "/transfers",
            {"from_account_id": sender, "to_account_id": receiver, "amount_paise": amount_paise},
        )
        for sender, receiver in pairs
    ]
    return send_at_once(client, requests, shared_key)[0]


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


def report(
    responses: list[tuple[str, str]], groups: dict[str, list[int]], expected: int
) -> bool:
    """Print the results. True if `expected` requests succeeded and the books match."""
    outcomes = Counter(outcome for outcome, _ in responses)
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
    return succeeded == expected and server_errors == 0 and mismatched == 0


def overspend(client: httpx2.Client) -> bool:
    print(f"Scenario 1: {REQUESTS} transfers of 8000 paise from a balance of 10000")
    sender = create_account(client, "demo sender", deposit_paise=10_000)
    receivers = [create_account(client, f"demo receiver {n}") for n in range(1, 6)]
    pairs = [(sender, receivers[i % len(receivers)]) for i in range(REQUESTS)]
    responses = send_transfers(client, pairs, amount_paise=8_000)
    return report(responses, {"Sender": [sender], "Receivers": receivers}, expected=1)


def both_directions(client: httpx2.Client) -> bool:
    print(f"Scenario 2: {REQUESTS} transfers of 100 paise between A and B, half each way")
    # Each account can afford all of its transfers, so every one must succeed.
    a = create_account(client, "demo A", deposit_paise=10_000)
    b = create_account(client, "demo B", deposit_paise=10_000)
    pairs = [(a, b) if i % 2 else (b, a) for i in range(REQUESTS)]
    responses = send_transfers(client, pairs, amount_paise=100)
    return report(responses, {"A": [a], "B": [b]}, expected=REQUESTS)


def same_key(client: httpx2.Client) -> bool:
    print(f"Scenario 3: one transfer of 100 paise sent {REQUESTS} times with the same key")
    # The sender can afford every request, so only the key prevents duplicates.
    sender = create_account(client, "demo sender", deposit_paise=10_000)
    receiver = create_account(client, "demo receiver")
    pairs = [(sender, receiver)] * REQUESTS
    responses = send_transfers(client, pairs, amount_paise=100, shared_key=new_key())
    passed = report(
        responses, {"Sender": [sender], "Receiver": [receiver]}, expected=REQUESTS
    )

    query = select(func.count()).where(Transfer.from_account_id == sender)
    with SessionLocal() as session:
        transfers = session.scalar(query)
    distinct = len(set(responses))
    print(f"  Transfers created:     {transfers} (expected 1)")
    print(f"  Distinct responses:    {distinct} (expected 1)")
    return passed and transfers == 1 and distinct == 1


def many_deposits(client: httpx2.Client) -> bool:
    print(f"Scenario 4: {DEPOSITS} deposits of 100 paise into {DEPOSITS} wallets at once")
    wallets = [create_account(client, f"demo wallet {n}") for n in range(DEPOSITS)]
    requests = [(w, f"/accounts/{w}/deposits", {"amount_paise": 100}) for w in wallets]
    responses, seconds = send_at_once(client, requests)
    sources = sorted(
        {json.loads(body)["from_account_id"] for outcome, body in responses if outcome == "HTTP 201"}
    )
    passed = report(
        responses, {"Wallets": wallets, "External accounts": sources}, expected=DEPOSITS
    )
    print(f"  External accounts used: {len(sources)}")
    print(f"  Time for the deposits:  {seconds:.2f} s")
    return passed


def key_per_account(client: httpx2.Client) -> bool:
    print(
        f"Scenario 5: one key, sent {REQUESTS} times by one account and once by each "
        f"of {REQUESTS} others, all at once"
    )
    # Keys belong to the sender: the repeats are one transfer, the others are
    # independent transfers that happen to use the same key string.
    receiver = create_account(client, "demo key receiver")
    repeater = create_account(client, "demo key repeater", deposit_paise=10_000)
    others = [
        create_account(client, f"demo key sender {n}", deposit_paise=1_000)
        for n in range(REQUESTS)
    ]
    pairs = [(repeater, receiver)] * REQUESTS + [(sender, receiver) for sender in others]
    responses = send_transfers(client, pairs, amount_paise=100, shared_key=new_key())
    passed = report(
        responses,
        {"Repeater": [repeater], "Other senders": others, "Receiver": [receiver]},
        expected=2 * REQUESTS,
    )

    query = (
        select(Transfer.from_account_id, func.count())
        .where(Transfer.to_account_id == receiver)
        .group_by(Transfer.from_account_id)
    )
    with SessionLocal() as session:
        counts = dict(session.execute(query).all())
    repeater_transfers = counts.get(repeater, 0)
    others_with_one = sum(counts.get(sender) == 1 for sender in others)
    distinct = len(set(responses[:REQUESTS]))
    print(f"  Repeater transfers:    {repeater_transfers} (expected 1)")
    print(f"  Repeater responses:    {distinct} distinct (expected 1)")
    print(f"  Others with 1 transfer: {others_with_one} of {REQUESTS}")
    return passed and repeater_transfers == 1 and distinct == 1 and others_with_one == REQUESTS


def reconciliation_ok(client: httpx2.Client) -> bool:
    response = client.get("/reconciliation")
    response.raise_for_status()
    report = response.json()
    print(f"Reconciliation: {'ok' if report['ok'] else 'NOT ok'}")
    for problem in report["problems"]:
        print(f"  {problem}")
    return report["ok"]


def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    results = []
    with httpx2.Client(base_url=base_url, timeout=60) as client:
        for scenario in (overspend, both_directions, same_key, many_deposits, key_per_account):
            results.append(scenario(client))
            print(f"  {'PASS' if results[-1] else 'FAIL'}")
        results.append(reconciliation_ok(client))
    print("PASS" if all(results) else "FAIL")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
