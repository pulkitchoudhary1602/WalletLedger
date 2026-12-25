"""Tests for the ten external system accounts. They need the database running
with migrations applied. The fixtures in conftest.py roll back their data."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, func, select

from app import services
from app.models import Account, LedgerEntry, Transfer
from tests.helpers import create_account, post

EXTERNAL_NAMES = ["external", *(f"external-{n}" for n in range(2, 11))]


def system_account_id(connection: Connection, name: str) -> int:
    return connection.scalar(
        select(Account.id).where(Account.account_type == "system", Account.name == name)
    )


def deposit(client: TestClient, account_id: int, amount: int, key: str | None = None):
    return post(client, f"/accounts/{account_id}/deposits", {"amount_paise": amount}, key)


def test_ten_external_accounts_exist(connection: Connection):
    names = connection.scalars(
        select(Account.name).where(Account.account_type == "system").order_by(Account.id)
    ).all()

    assert names == EXTERNAL_NAMES


def test_deposits_spread_over_external_accounts(client: TestClient, connection: Connection):
    alice = create_account(client, "alice")

    sources = [deposit(client, alice, 10).json()["from_account_id"] for _ in range(40)]

    names = set(
        connection.scalars(select(Account.name).where(Account.id.in_(sources))).all()
    )
    # 40 deposits all picking the same one of ten accounts has odds of 1 in 10^39.
    assert len(names) > 1
    assert names <= set(EXTERNAL_NAMES)
    total = connection.scalar(select(func.sum(Account.balance_paise)))
    assert total == 0
    assert client.get("/reconciliation").json()["ok"] is True


def test_deposit_into_an_external_account_is_rejected(
    client: TestClient, connection: Connection
):
    external_3 = system_account_id(connection, "external-3")
    alice = create_account(client, "alice", balance_paise=500)

    deposit_response = deposit(client, external_3, 100)
    body = {"from_account_id": alice, "to_account_id": external_3, "amount_paise": 100}
    transfer_response = post(client, "/transfers", body)

    for response in (deposit_response, transfer_response):
        assert response.status_code == 400
        assert response.json() == {"detail": f"Account {external_3} is a system account"}


def test_statement_for_an_external_account(client: TestClient, connection: Connection):
    # Skip entries that were already in the database before this test.
    last_id_before = connection.scalar(select(func.max(LedgerEntry.id)))
    alice = create_account(client, "alice")
    deposit_body = deposit(client, alice, 700).json()
    source = deposit_body["from_account_id"]
    params = {"after_id": last_id_before} if last_id_before else {}

    response = client.get(f"/accounts/{source}/statement", params=params)

    assert response.status_code == 200
    result = response.json()
    stored = connection.scalar(select(Account.balance_paise).where(Account.id == source))
    [entry] = result["entries"]
    assert (entry["transfer_id"], entry["direction"], entry["counterparty_account_id"]) == (
        deposit_body["id"],
        "debit",
        alice,
    )
    assert entry["balance_after_paise"] == stored == result["balance_paise"]


def test_replay_returns_the_same_source(
    client: TestClient, connection: Connection, monkeypatch: pytest.MonkeyPatch
):
    alice = create_account(client, "alice")
    key = str(uuid4())
    first = deposit(client, alice, 500, key)
    picks = []
    monkeypatch.setattr(services, "_pick_deposit_source", lambda ids: picks.append(ids))

    replay = deposit(client, alice, 500, key)

    assert replay.status_code == 201
    assert replay.content == first.content
    assert picks == []  # the replay never chose an account
    query = select(func.count()).where(Transfer.to_account_id == alice)
    assert connection.scalar(query) == 1


def test_single_external_mode_uses_only_the_first(
    client: TestClient, connection: Connection, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(services, "SINGLE_EXTERNAL_ACCOUNT", True)
    alice = create_account(client, "alice")

    sources = {deposit(client, alice, 10).json()["from_account_id"] for _ in range(10)}

    assert sources == {system_account_id(connection, "external")}
