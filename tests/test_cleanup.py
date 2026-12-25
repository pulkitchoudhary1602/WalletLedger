"""Idempotency key cleanup tests. They need the database running with
migrations applied. The fixtures in conftest.py roll back their data."""

from collections.abc import Callable
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, func, select, text
from sqlalchemy.orm import Session

from app.cleanup import count_expired_keys, delete_expired_keys
from app.models import IdempotencyKey, LedgerEntry, Transfer
from scripts import cleanup_idempotency_keys
from tests.helpers import balance, create_account, post


@pytest.fixture
def session_factory(connection: Connection) -> Callable[[], Session]:
    """Sessions inside the test transaction. Their commits only release savepoints."""
    return lambda: Session(connection, join_transaction_mode="create_savepoint")


def deposit(client: TestClient, account_id: int, amount: int, key: str) -> dict:
    response = post(client, f"/accounts/{account_id}/deposits", {"amount_paise": amount}, key)
    assert response.status_code == 201
    return response.json()


def backdate(connection: Connection, key: str, hours: int = 25) -> None:
    connection.execute(
        text(
            "UPDATE idempotency_keys SET created_at = now() - make_interval(hours => :h)"
            " WHERE key = :key"
        ),
        {"h": hours, "key": key},
    )


def key_exists(connection: Connection, key: str) -> bool:
    query = select(func.count()).where(IdempotencyKey.key == key)
    return connection.scalar(query) == 1


def test_expired_keys_are_deleted_and_recent_keys_kept(
    client: TestClient, connection: Connection, session_factory
):
    alice = create_account(client, "alice")
    old_keys = [str(uuid4()) for _ in range(5)]
    recent_key = str(uuid4())
    for key in [*old_keys, recent_key]:
        deposit(client, alice, 100, key)
    # Keys that are already in the database, so the totals below are exact.
    with session_factory() as session:
        already_expired = count_expired_keys(session, 24)
    for key in old_keys:
        backdate(connection, key)
    backdate(connection, recent_key, hours=23)

    with session_factory() as session:
        deleted = delete_expired_keys(session, retention_hours=24, batch_size=2)

    assert deleted == already_expired + 5
    assert not any(key_exists(connection, key) for key in old_keys)
    assert key_exists(connection, recent_key)


def test_cleanup_keeps_transfers_and_reconciliation_ok(
    client: TestClient, connection: Connection, session_factory
):
    alice = create_account(client, "alice")
    key = str(uuid4())
    transfer_id = deposit(client, alice, 500, key)["id"]
    backdate(connection, key)

    with session_factory() as session:
        delete_expired_keys(session, retention_hours=24)

    assert not key_exists(connection, key)
    assert connection.scalar(select(Transfer.amount_paise).where(Transfer.id == transfer_id)) == 500
    entries = connection.execute(
        select(LedgerEntry.direction, LedgerEntry.amount_paise).where(
            LedgerEntry.transfer_id == transfer_id
        )
    ).all()
    assert sorted(entries) == [("credit", 500), ("debit", 500)]
    assert balance(client, alice) == 500
    assert client.get("/reconciliation").json()["ok"] is True


def test_replay_after_cleanup_creates_a_new_transfer(
    client: TestClient, connection: Connection, session_factory
):
    # The trade-off of deleting keys: a key protects against duplicates only
    # within the retention window. A client that retries after its key has been
    # deleted moves the money a second time. Clients must not retry older
    # requests than the window allows.
    alice = create_account(client, "alice")
    key = str(uuid4())
    first = deposit(client, alice, 500, key)
    assert deposit(client, alice, 500, key) == first  # replay within the window
    backdate(connection, key)

    with session_factory() as session:
        delete_expired_keys(session, retention_hours=24)
    second = deposit(client, alice, 500, key)

    assert second["id"] != first["id"]
    assert balance(client, alice) == 1000


def test_dry_run_deletes_nothing(
    client: TestClient,
    connection: Connection,
    session_factory,
    capsys: pytest.CaptureFixture[str],
):
    alice = create_account(client, "alice")
    key = str(uuid4())
    deposit(client, alice, 100, key)
    backdate(connection, key)
    with session_factory() as session:
        expected = count_expired_keys(session, 24)

    exit_code = cleanup_idempotency_keys.main(["--dry-run"], session_factory)

    assert exit_code == 0
    assert capsys.readouterr().out == (
        f"Would delete {expected} idempotency keys older than 24 hours\n"
    )
    assert key_exists(connection, key)


@pytest.mark.parametrize("hours", ["0", "-1", "abc"])
def test_script_rejects_hours_below_one(hours: str, session_factory):
    with pytest.raises(SystemExit) as exc:
        cleanup_idempotency_keys.main(["--hours", hours], session_factory)

    assert exc.value.code == 2
