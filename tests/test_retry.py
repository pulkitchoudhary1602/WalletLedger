"""Retry tests. They need the database running with migrations applied. The
fixtures in conftest.py roll back their data.

Each request's session works inside a savepoint of the test's outer transaction.
The retry rolls back to that savepoint, so a failed attempt is undone without
ending the outer transaction, just as a real rollback undoes it in production.
"""

from collections.abc import Callable
from uuid import uuid4

import psycopg.errors
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, event, func, select
from sqlalchemy.exc import OperationalError

from app import retry, services
from app.models import IdempotencyKey, LedgerEntry, Transfer
from tests.helpers import balance, create_account, post


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    pauses: list[float] = []
    monkeypatch.setattr(retry, "_sleep", pauses.append)
    return pauses


def counting(monkeypatch: pytest.MonkeyPatch, name: str, fail: Callable[[int], bool]):
    """Wrap services.<name>. Call n raises a deadlock error if fail(n) is true."""
    original = getattr(services, name)
    calls = []

    def wrapper(*args, **kwargs):
        calls.append(1)
        if fail(len(calls)):
            raise OperationalError(
                "SELECT ... FOR UPDATE", {}, psycopg.errors.DeadlockDetected("forced")
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(services, name, wrapper)
    return calls


def counts(connection: Connection) -> tuple[int, int, int]:
    return tuple(
        connection.scalar(select(func.count()).select_from(model))
        for model in (Transfer, LedgerEntry, IdempotencyKey)
    )


def transfer_body(sender: int, receiver: int, amount: int) -> dict:
    return {"from_account_id": sender, "to_account_id": receiver, "amount_paise": amount}


def test_deadlock_on_first_attempt_is_retried(
    client: TestClient,
    connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    no_backoff: list[float],
    caplog: pytest.LogCaptureFixture,
):
    alice = create_account(client, "alice", balance_paise=500)
    bob = create_account(client, "bob")
    before = counts(connection)
    # Fails after the key has been claimed, so the retry must undo the claim.
    calls = counting(monkeypatch, "_lock_accounts", fail=lambda n: n == 1)
    key = str(uuid4())

    response = post(client, "/transfers", transfer_body(alice, bob, 200), key)

    assert response.status_code == 201
    assert len(calls) == 2
    assert counts(connection) == (before[0] + 1, before[1] + 2, before[2] + 1)
    assert balance(client, alice) == 300
    assert len(no_backoff) == 1 and 0.01 <= no_backoff[0] <= 0.05
    assert "Retrying transfer after attempt 1 of 3 failed: deadlock_detected" in caplog.text

    # A replay still returns the original response and moves nothing.
    replay = post(client, "/transfers", transfer_body(alice, bob, 200), key)
    assert replay.status_code == 201
    assert replay.content == response.content
    assert len(calls) == 2
    assert balance(client, alice) == 300


def test_failure_on_every_attempt_returns_503_and_writes_nothing(
    client: TestClient,
    connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    alice = create_account(client, "alice")
    before = counts(connection)
    calls = counting(monkeypatch, "_lock_accounts", fail=lambda n: True)
    key = str(uuid4())

    response = post(client, f"/accounts/{alice}/deposits", {"amount_paise": 500}, key)

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert len(calls) == retry.MAX_ATTEMPTS
    assert counts(connection) == before
    assert balance(client, alice) == 0
    assert "deposit failed after 3 attempts, last error: deadlock_detected" in caplog.text

    # The key was not used up: the same request works once the database recovers.
    monkeypatch.undo()
    assert post(client, f"/accounts/{alice}/deposits", {"amount_paise": 500}, key).status_code == 201


def test_insufficient_funds_is_not_retried(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, no_backoff: list[float]
):
    alice = create_account(client, "alice", balance_paise=100)
    bob = create_account(client, "bob")
    calls = counting(monkeypatch, "_post_transfer", fail=lambda n: False)

    response = post(client, "/transfers", transfer_body(alice, bob, 200))

    assert response.status_code == 409
    assert len(calls) == 1
    assert no_backoff == []


def test_key_deleted_during_claim_is_retried(
    client: TestClient, connection: Connection, caplog: pytest.LogCaptureFixture
):
    alice = create_account(client, "alice")
    key = str(uuid4())
    body = {"amount_paise": 500}
    original = post(client, f"/accounts/{alice}/deposits", body, key)
    before = counts(connection)
    deleted = []

    # Simulate the cleanup script: right after the claim finds the existing key,
    # delete it, so reading it back finds nothing.
    def delete_after_conflict(conn, cursor, statement, parameters, context, many):
        claim_found_existing = (
            statement.startswith("INSERT INTO idempotency_keys") and cursor.rowcount == 0
        )
        if claim_found_existing and not deleted:
            cursor.connection.execute(
                "DELETE FROM idempotency_keys WHERE key = %s", (parameters["key"],)
            )
            deleted.append(parameters["key"])

    event.listen(connection, "after_cursor_execute", delete_after_conflict)
    try:
        response = post(client, f"/accounts/{alice}/deposits", body, key)
    finally:
        event.remove(connection, "after_cursor_execute", delete_after_conflict)

    assert deleted == [key]
    assert response.status_code == 201
    assert "failed: idempotency key deleted during claim" in caplog.text
    # In this test the deletion happens inside the request's own transaction, so
    # the retry's rollback restores the key and the second attempt is a replay.
    # In production the cleanup commits separately, and the retry claims the key
    # afresh and makes a new transfer.
    assert response.content == original.content
    assert counts(connection) == before
