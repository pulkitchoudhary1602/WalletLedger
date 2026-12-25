"""Reconciliation tests. They need the database running with migrations applied.
The fixtures in conftest.py roll back their data, including the corruption."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, insert, select, text, update

from app.models import Account, LedgerEntry, Transfer
from tests.helpers import create_account, post


def reconcile(client: TestClient) -> dict:
    response = client.get("/reconciliation")
    assert response.status_code == 200
    return response.json()


def problems_by_check(report: dict) -> dict[str, dict]:
    return {problem["check"]: problem for problem in report["problems"]}


@pytest.fixture
def alice_and_bob(client: TestClient) -> tuple[int, int]:
    alice = create_account(client, "alice", balance_paise=500)
    bob = create_account(client, "bob")
    body = {"from_account_id": alice, "to_account_id": bob, "amount_paise": 200}
    assert post(client, "/transfers", body).status_code == 201
    return alice, bob


def test_clean_state_is_ok(client: TestClient, alice_and_bob: tuple[int, int]):
    report = reconcile(client)

    assert report["ok"] is True
    assert report["problems"] == []
    assert len(report["checks"]) == 7
    assert all(check["ok"] for check in report["checks"])


def test_changed_balance_is_reported(
    client: TestClient, connection: Connection, alice_and_bob: tuple[int, int]
):
    alice, _ = alice_and_bob
    connection.execute(
        update(Account)
        .where(Account.id == alice)
        .values(balance_paise=Account.balance_paise + 1)
    )

    report = reconcile(client)

    assert report["ok"] is False
    problems = problems_by_check(report)
    # Alice's last entry no longer matches her stored balance either.
    assert set(problems) == {
        "account_balance",
        "balances_sum_to_zero",
        "entry_running_balance",
    }
    assert problems["account_balance"]["ids"] == [alice]
    last_entry = connection.scalar(
        select(LedgerEntry.id)
        .where(LedgerEntry.account_id == alice)
        .order_by(LedgerEntry.id.desc())
    )
    assert problems["entry_running_balance"]["ids"] == [last_entry]
    assert problems["account_balance"]["total"] == 1
    assert problems["balances_sum_to_zero"]["detail"] == "balances sum to 1 paise"


def test_transfer_without_entries_is_reported(
    client: TestClient, connection: Connection, alice_and_bob: tuple[int, int]
):
    alice, bob = alice_and_bob
    transfer_id = connection.scalar(
        insert(Transfer)
        .values(from_account_id=alice, to_account_id=bob, amount_paise=100)
        .returning(Transfer.id)
    )

    report = reconcile(client)

    problems = problems_by_check(report)
    assert set(problems) == {"transfer_entries"}
    assert problems["transfer_entries"]["ids"] == [transfer_id]


def test_ids_are_capped_but_total_is_counted(
    client: TestClient, connection: Connection, alice_and_bob: tuple[int, int]
):
    alice, bob = alice_and_bob
    first_id = connection.scalar(select(Transfer.id).order_by(Transfer.id.desc()))
    connection.execute(
        text("""
            INSERT INTO transfers (from_account_id, to_account_id, amount_paise)
            SELECT :alice, :bob, 1 FROM generate_series(1, 150)
        """),
        {"alice": alice, "bob": bob},
    )

    problem = problems_by_check(reconcile(client))["transfer_entries"]

    assert problem["total"] == 150
    assert len(problem["ids"]) == 100
    assert problem["ids"] == sorted(problem["ids"])
    assert problem["ids"][0] > first_id


@pytest.mark.parametrize(
    ("corrupt", "flagged"),
    [
        # A wrong first entry also breaks the step to the entry after it.
        ("first", ["first", "last"]),
        # A wrong last entry also disagrees with the account's balance.
        ("last", ["last"]),
    ],
)
def test_corrupted_running_balance_is_reported(
    client: TestClient,
    connection: Connection,
    alice_and_bob: tuple[int, int],
    corrupt: str,
    flagged: list[str],
):
    alice, _ = alice_and_bob
    # Alice has two entries: the 500 deposit, then the 200 transfer to Bob.
    first, last = connection.scalars(
        select(LedgerEntry.id)
        .where(LedgerEntry.account_id == alice)
        .order_by(LedgerEntry.id)
    ).all()
    entry_ids = {"first": first, "last": last}
    # Ledger entries are append-only. Switch the trigger off inside this test's
    # transaction only; the rollback at the end restores it.
    connection.execute(text("ALTER TABLE ledger_entries DISABLE TRIGGER ledger_entries_append_only"))
    connection.execute(
        update(LedgerEntry)
        .where(LedgerEntry.id == entry_ids[corrupt])
        .values(balance_after_paise=LedgerEntry.balance_after_paise + 1)
    )
    connection.execute(text("ALTER TABLE ledger_entries ENABLE TRIGGER ledger_entries_append_only"))

    report = reconcile(client)

    problems = problems_by_check(report)
    assert set(problems) == {"entry_running_balance"}
    assert problems["entry_running_balance"]["ids"] == [entry_ids[n] for n in flagged]
    assert problems["entry_running_balance"]["total"] == len(flagged)
