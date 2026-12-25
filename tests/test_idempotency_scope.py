"""Idempotency keys belong to an account: the sender of a transfer, the wallet of
a deposit. These tests need the database running with migrations applied. The
fixtures in conftest.py roll back their data."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, func, select, text
from sqlalchemy.orm import Session

from app.cleanup import delete_expired_keys
from app.models import IdempotencyKey, Transfer
from tests.helpers import balance, create_account, post

UNKNOWN = 2**63 - 1


@pytest.fixture
def accounts(client: TestClient) -> tuple[int, int, int]:
    """Alice and Bob with 1000 paise each, and Carol with nothing."""
    alice = create_account(client, "alice", balance_paise=1000)
    bob = create_account(client, "bob", balance_paise=1000)
    carol = create_account(client, "carol")
    return alice, bob, carol


def transfer(client: TestClient, sender: int, receiver: int, amount: int, key: str):
    body = {"from_account_id": sender, "to_account_id": receiver, "amount_paise": amount}
    return post(client, "/transfers", body, key)


def owners_of(connection: Connection, key: str) -> list[int]:
    return connection.scalars(
        select(IdempotencyKey.owner_account_id)
        .where(IdempotencyKey.key == key)
        .order_by(IdempotencyKey.owner_account_id)
    ).all()


def test_two_accounts_can_use_the_same_key(
    client: TestClient, connection: Connection, accounts: tuple[int, int, int]
):
    alice, bob, carol = accounts
    key = str(uuid4())

    from_alice = transfer(client, alice, carol, 100, key)
    from_bob = transfer(client, bob, carol, 200, key)

    assert from_alice.status_code == from_bob.status_code == 201
    assert from_alice.json()["id"] != from_bob.json()["id"]
    assert owners_of(connection, key) == sorted([alice, bob])
    assert balance(client, carol) == 300
    # A deposit into Carol is Carol's key, not Alice's or Bob's, so it is new too.
    deposit = post(client, f"/accounts/{carol}/deposits", {"amount_paise": 5}, key)
    assert deposit.status_code == 201
    assert balance(client, carol) == 305


def test_replay_by_the_same_account_returns_the_original(
    client: TestClient, connection: Connection, accounts: tuple[int, int, int]
):
    alice, bob, carol = accounts
    key = str(uuid4())
    first = transfer(client, alice, carol, 100, key)
    transfer(client, bob, carol, 100, key)  # another owner of the same key string

    replay = transfer(client, alice, carol, 100, key)

    assert replay.status_code == 201
    assert replay.content == first.content
    query = select(func.count()).where(Transfer.from_account_id == alice, Transfer.to_account_id == carol)
    assert connection.scalar(query) == 1
    assert balance(client, alice) == 900


def test_same_account_and_key_with_a_different_body_is_rejected(
    client: TestClient, accounts: tuple[int, int, int]
):
    alice, _, carol = accounts
    key = str(uuid4())
    assert transfer(client, alice, carol, 100, key).status_code == 201

    response = transfer(client, alice, carol, 101, key)

    assert response.status_code == 422
    assert "different request" in response.json()["detail"]
    assert balance(client, alice) == 900


@pytest.mark.parametrize("unknown_side", ["sender", "receiver", "wallet"])
def test_unknown_account_returns_404_and_stores_no_key(
    client: TestClient,
    connection: Connection,
    accounts: tuple[int, int, int],
    unknown_side: str,
):
    alice, _, _ = accounts
    key = str(uuid4())

    if unknown_side == "sender":
        response = transfer(client, UNKNOWN, alice, 100, key)
    elif unknown_side == "receiver":
        response = transfer(client, alice, UNKNOWN, 100, key)
    else:
        response = post(client, f"/accounts/{UNKNOWN}/deposits", {"amount_paise": 100}, key)

    assert response.status_code == 404
    assert response.json() == {"detail": f"Account {UNKNOWN} not found"}
    assert owners_of(connection, key) == []


def test_cleanup_deletes_only_the_expired_owner_of_a_key(
    client: TestClient, connection: Connection, accounts: tuple[int, int, int]
):
    alice, bob, carol = accounts
    key = str(uuid4())
    transfer(client, alice, carol, 100, key)
    transfer(client, bob, carol, 100, key)
    connection.execute(
        text(
            "UPDATE idempotency_keys SET created_at = now() - interval '25 hours'"
            " WHERE key = :key AND owner_account_id = :owner"
        ),
        {"key": key, "owner": alice},
    )

    with Session(connection, join_transaction_mode="create_savepoint") as session:
        deleted = delete_expired_keys(session, retention_hours=24)

    assert deleted >= 1
    assert owners_of(connection, key) == [bob]
    assert client.get("/reconciliation").json()["ok"] is True
