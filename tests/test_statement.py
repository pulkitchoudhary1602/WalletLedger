"""Statement endpoint tests. They need the database running with migrations
applied. The fixtures in conftest.py roll back their data."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, func, select, text

from app.models import Account, LedgerEntry
from tests.helpers import balance, create_account, post


def statement(client: TestClient, account_id: int, **params) -> dict:
    response = client.get(f"/accounts/{account_id}/statement", params=params)
    assert response.status_code == 200
    return response.json()


def summary(entries: list[dict]) -> list[tuple]:
    return [
        (
            e["direction"],
            e["amount_paise"],
            e["counterparty_account_id"],
            e["balance_after_paise"],
        )
        for e in entries
    ]


@pytest.fixture
def alice_and_bob(client: TestClient) -> tuple[int, int]:
    """Alice: +500 and +300 deposits, -200 to Bob, +50 back from Bob. Ends at 650."""
    alice = create_account(client, "alice")
    bob = create_account(client, "bob")
    for amount in (500, 300):
        post(client, f"/accounts/{alice}/deposits", {"amount_paise": amount})
    for sender, receiver, amount in ((alice, bob, 200), (bob, alice, 50)):
        body = {
            "from_account_id": sender,
            "to_account_id": receiver,
            "amount_paise": amount,
        }
        assert post(client, "/transfers", body).status_code == 201
    return alice, bob


def external_id(connection: Connection) -> int:
    return connection.scalar(
        select(Account.id).where(
            Account.account_type == "system", Account.name == "external"
        )
    )


def test_empty_account(client: TestClient):
    alice = create_account(client, "alice")

    assert statement(client, alice) == {
        "balance_paise": 0,
        "entries": [],
        "next_after_id": None,
    }


def test_running_balance_after_deposits_and_transfers(
    client: TestClient, connection: Connection, alice_and_bob: tuple[int, int]
):
    alice, bob = alice_and_bob
    external = external_id(connection)

    result = statement(client, alice)

    assert summary(result["entries"]) == [
        ("credit", 500, external, 500),
        ("credit", 300, external, 800),
        ("debit", 200, bob, 600),
        ("credit", 50, bob, 650),
    ]
    ids = [e["id"] for e in result["entries"]]
    assert ids == sorted(ids)
    assert result["balance_paise"] == 650
    assert result["next_after_id"] is None


def test_second_page_continues_the_running_balance(
    client: TestClient, alice_and_bob: tuple[int, int]
):
    alice, bob = alice_and_bob

    first = statement(client, alice, limit=2)
    second = statement(client, alice, limit=2, after_id=first["next_after_id"])

    assert [e["balance_after_paise"] for e in first["entries"]] == [500, 800]
    assert first["next_after_id"] == first["entries"][-1]["id"]
    assert summary(second["entries"]) == [
        ("debit", 200, bob, 600),
        ("credit", 50, bob, 650),
    ]
    # Exactly 4 entries, so the second full page is also the last.
    assert second["next_after_id"] is None


def test_system_account_statement(client: TestClient, connection: Connection):
    external = external_id(connection)
    # Skip entries that were already in the database before this test.
    last_id_before = connection.scalar(select(func.max(LedgerEntry.id)))
    alice = create_account(client, "alice", balance_paise=500)
    params = {"after_id": last_id_before} if last_id_before else {}

    result = statement(client, external, **params)

    stored = connection.scalar(select(Account.balance_paise).where(Account.id == external))
    assert summary(result["entries"]) == [("debit", 500, alice, stored)]
    assert result["balance_paise"] == stored


def test_last_balance_after_matches_stored_balance(
    client: TestClient, alice_and_bob: tuple[int, int]
):
    for account_id in alice_and_bob:
        result = statement(client, account_id)

        assert result["entries"][-1]["balance_after_paise"] == balance(client, account_id)
        assert result["balance_paise"] == balance(client, account_id)


@pytest.mark.parametrize("limit", [0, 201, -1, "abc", 10.5])
def test_invalid_limit_is_rejected(client: TestClient, limit: object):
    alice = create_account(client, "alice")

    response = client.get(f"/accounts/{alice}/statement", params={"limit": limit})

    assert response.status_code == 422


def test_unknown_account_returns_404(client: TestClient):
    response = client.get(f"/accounts/{2**63 - 1}/statement")

    assert response.status_code == 404
    assert response.json() == {"detail": f"Account {2**63 - 1} not found"}


def test_statement_matches_the_old_window_function(
    client: TestClient, connection: Connection, alice_and_bob: tuple[int, int]
):
    """The stored balances give the same output as the running sum used before."""
    for account_id in (*alice_and_bob, external_id(connection)):
        expected = connection.execute(
            text("""
                SELECT id, sum(CASE WHEN direction = 'credit' THEN amount_paise
                                    ELSE -amount_paise END)
                           OVER (ORDER BY id)::bigint
                FROM ledger_entries WHERE account_id = :account_id ORDER BY id
            """),
            {"account_id": account_id},
        ).all()
        entries, after = [], None
        while True:
            params = {"limit": 3} | ({"after_id": after} if after else {})
            page = statement(client, account_id, **params)
            entries += page["entries"]
            after = page["next_after_id"]
            if after is None:
                break

        assert [(e["id"], e["balance_after_paise"]) for e in entries] == [
            tuple(row) for row in expected
        ]
