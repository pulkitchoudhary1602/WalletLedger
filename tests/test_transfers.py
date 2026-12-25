"""These tests need the database running with migrations applied.

Each test runs inside one outer transaction that is always rolled back. The
service's commits only release savepoints inside it, so no data is left behind.
"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session

from app.db import engine, get_session
from app.main import app
from app.models import Account, IdempotencyKey, LedgerEntry, Transfer


@pytest.fixture
def connection() -> Iterator[Connection]:
    with engine.connect() as connection:
        outer = connection.begin()
        yield connection
        outer.rollback()


@pytest.fixture
def client(connection: Connection) -> Iterator[TestClient]:
    def override_get_session() -> Iterator[Session]:
        with Session(
            connection, join_transaction_mode="create_savepoint"
        ) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client: TestClient, path: str, body: dict, key: str | None = None):
    """POST with the given Idempotency-Key, or a new one."""
    return client.post(path, json=body, headers={"Idempotency-Key": key or str(uuid4())})


def create_account(client: TestClient, name: str, balance_paise: int = 0) -> int:
    response = client.post("/accounts", json={"name": name})
    assert response.status_code == 201
    account_id = response.json()["id"]
    if balance_paise:
        response = post(
            client, f"/accounts/{account_id}/deposits", {"amount_paise": balance_paise}
        )
        assert response.status_code == 201
    return account_id


def balance(client: TestClient, account_id: int) -> int:
    return client.get(f"/accounts/{account_id}").json()["balance_paise"]


def external_account(connection: Connection):
    return connection.execute(
        select(Account.id, Account.balance_paise).where(
            Account.account_type == "system", Account.name == "external"
        )
    ).one()


def entries(connection: Connection, transfer_id: int) -> set[tuple[int, str, int]]:
    rows = connection.execute(
        select(
            LedgerEntry.account_id, LedgerEntry.direction, LedgerEntry.amount_paise
        ).where(LedgerEntry.transfer_id == transfer_id)
    )
    return {tuple(row) for row in rows}


def row_counts(connection: Connection) -> tuple[int, int]:
    return (
        connection.scalar(select(func.count()).select_from(Transfer)),
        connection.scalar(select(func.count()).select_from(LedgerEntry)),
    )


def test_deposit_moves_money_from_external(client: TestClient, connection: Connection):
    alice = create_account(client, "alice")
    external_before = external_account(connection)

    response = post(client, f"/accounts/{alice}/deposits", {"amount_paise": 500})

    assert response.status_code == 201
    assert balance(client, alice) == 500
    external_after = external_account(connection)
    assert external_after.balance_paise == external_before.balance_paise - 500
    assert entries(connection, response.json()["id"]) == {
        (external_after.id, "debit", 500),
        (alice, "credit", 500),
    }


def test_transfer_moves_money_between_users(
    client: TestClient, connection: Connection
):
    alice = create_account(client, "alice", balance_paise=500)
    bob = create_account(client, "bob")

    response = post(
        client,
        "/transfers",
        {"from_account_id": alice, "to_account_id": bob, "amount_paise": 200},
    )

    assert response.status_code == 201
    assert balance(client, alice) == 300
    assert balance(client, bob) == 200
    assert entries(connection, response.json()["id"]) == {
        (alice, "debit", 200),
        (bob, "credit", 200),
    }


def test_insufficient_funds_writes_nothing(client: TestClient, connection: Connection):
    alice = create_account(client, "alice", balance_paise=100)
    bob = create_account(client, "bob")
    counts_before = row_counts(connection)

    response = post(
        client,
        "/transfers",
        {"from_account_id": alice, "to_account_id": bob, "amount_paise": 101},
    )

    assert response.status_code == 409
    assert "insufficient funds" in response.json()["detail"]
    assert row_counts(connection) == counts_before
    assert balance(client, alice) == 100
    assert balance(client, bob) == 0


@pytest.mark.parametrize("amount", [10.5, "100", 0, -1])
def test_invalid_amount_is_rejected(
    client: TestClient, connection: Connection, amount: object
):
    alice = create_account(client, "alice")
    counts_before = row_counts(connection)

    response = post(client, f"/accounts/{alice}/deposits", {"amount_paise": amount})

    assert response.status_code == 422
    assert row_counts(connection) == counts_before
    assert balance(client, alice) == 0


def test_transfer_rejects_bad_accounts(client: TestClient, connection: Connection):
    alice = create_account(client, "alice", balance_paise=500)
    external = external_account(connection).id
    unknown = 2**63 - 1

    def status(from_id: int, to_id: int) -> int:
        body = {"from_account_id": from_id, "to_account_id": to_id, "amount_paise": 1}
        return post(client, "/transfers", body).status_code

    assert status(alice, unknown) == 404
    assert status(alice, alice) == 400
    assert status(external, alice) == 400
    assert status(alice, external) == 400


def test_replay_returns_same_response_without_a_second_transfer(
    client: TestClient, connection: Connection
):
    alice = create_account(client, "alice", balance_paise=500)
    bob = create_account(client, "bob")
    deposit = (f"/accounts/{alice}/deposits", {"amount_paise": 100})
    transfer = (
        "/transfers",
        {"from_account_id": alice, "to_account_id": bob, "amount_paise": 200},
    )

    for path, body in (deposit, transfer):
        key = str(uuid4())
        first = post(client, path, body, key)
        counts_after_first = row_counts(connection)
        replay = post(client, path, body, key)

        assert first.status_code == replay.status_code == 201
        assert replay.content == first.content
        assert row_counts(connection) == counts_after_first

    assert balance(client, alice) == 400
    assert balance(client, bob) == 200


def test_key_reused_for_a_different_request_is_rejected(
    client: TestClient, connection: Connection
):
    alice = create_account(client, "alice", balance_paise=500)
    bob = create_account(client, "bob")
    body = {"from_account_id": alice, "to_account_id": bob, "amount_paise": 200}
    key = str(uuid4())
    assert post(client, "/transfers", body, key).status_code == 201
    counts_before = row_counts(connection)

    different_amount = post(client, "/transfers", body | {"amount_paise": 201}, key)
    different_endpoint = post(
        client, f"/accounts/{bob}/deposits", {"amount_paise": 200}, key
    )

    for response in (different_amount, different_endpoint):
        assert response.status_code == 422
        assert "different request" in response.json()["detail"]
    assert row_counts(connection) == counts_before
    assert balance(client, alice) == 300
    assert balance(client, bob) == 200


def test_failed_request_does_not_use_up_the_key(
    client: TestClient, connection: Connection
):
    alice = create_account(client, "alice", balance_paise=100)
    bob = create_account(client, "bob")
    body = {"from_account_id": alice, "to_account_id": bob, "amount_paise": 200}
    key = str(uuid4())
    stored_key = select(IdempotencyKey.transfer_id).where(IdempotencyKey.key == key)

    assert post(client, "/transfers", body, key).status_code == 409
    assert connection.execute(stored_key).one_or_none() is None

    post(client, f"/accounts/{alice}/deposits", {"amount_paise": 100})
    retry = post(client, "/transfers", body, key)

    assert retry.status_code == 201
    assert connection.scalar(stored_key) == retry.json()["id"]
    assert balance(client, alice) == 0
    assert balance(client, bob) == 200


@pytest.mark.parametrize("headers", [{}, {"Idempotency-Key": "x" * 256}])
def test_missing_or_too_long_key_is_rejected(client: TestClient, headers: dict):
    alice = create_account(client, "alice")

    response = client.post(
        f"/accounts/{alice}/deposits", json={"amount_paise": 100}, headers=headers
    )

    assert response.status_code == 422
    assert balance(client, alice) == 0
