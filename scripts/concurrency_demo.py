"""Send simultaneous transfers from one account and check the books afterwards.

The sender can afford exactly one of the transfers. Run from the project root:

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

DEPOSIT_PAISE = 10_000
TRANSFER_PAISE = 8_000
REQUESTS = 50
RECEIVERS = 5


def post(client: httpx2.Client, path: str, body: dict) -> dict:
    response = client.post(path, json=body)
    response.raise_for_status()
    return response.json()


def send_transfers(client: httpx2.Client, sender: int, receivers: list[int]) -> Counter:
    """Send all transfers at once and count the results by outcome."""
    barrier = Barrier(REQUESTS)

    def send(i: int) -> str:
        body = {
            "from_account_id": sender,
            "to_account_id": receivers[i % RECEIVERS],
            "amount_paise": TRANSFER_PAISE,
        }
        barrier.wait()  # hold every thread until all are ready
        try:
            return f"HTTP {client.post('/transfers', json=body).status_code}"
        except httpx2.HTTPError as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(REQUESTS) as pool:
        # Warm up with simultaneous reads, so connections are already open. On a
        # cold server the first transfer often commits before the others start,
        # which hides the bug.
        list(pool.map(lambda _: client.get(f"/accounts/{sender}"), range(REQUESTS)))
        return Counter(pool.map(send, range(REQUESTS)))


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


def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    with httpx2.Client(base_url=base_url, timeout=60) as client:
        sender = post(client, "/accounts", {"name": "demo sender"})["id"]
        receivers = [
            post(client, "/accounts", {"name": f"demo receiver {n}"})["id"]
            for n in range(1, RECEIVERS + 1)
        ]
        post(client, f"/accounts/{sender}/deposits", {"amount_paise": DEPOSIT_PAISE})
        outcomes = send_transfers(client, sender, receivers)

    balances = read_balances([sender, *receivers])
    succeeded = outcomes["HTTP 201"]
    failures = {name: n for name, n in outcomes.items() if name != "HTTP 201"}
    mismatched = [id_ for id_, (stored, ledger) in balances.items() if stored != ledger]

    print(f"{REQUESTS} transfers of {TRANSFER_PAISE} paise from a balance of {DEPOSIT_PAISE}")
    print(f"Succeeded:                 {succeeded}")
    print(f"Failed:                    {sum(failures.values())} {failures or ''}")
    print(f"Sender balance, stored:    {balances[sender][0]}")
    print(f"Sender balance, ledger:    {balances[sender][1]}")
    print(f"Receivers total, stored:   {sum(balances[r][0] for r in receivers)}")
    print(f"Receivers total, ledger:   {sum(balances[r][1] for r in receivers)}")
    print(f"Accounts not matching:     {len(mismatched)} of {len(balances)}")

    passed = succeeded == 1 and not mismatched
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
