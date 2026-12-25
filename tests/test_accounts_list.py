"""GET /accounts tests. They need the database running with migrations applied.
The fixtures in conftest.py roll back their data."""

from fastapi.testclient import TestClient
from sqlalchemy import Connection, select

from app.models import Account
from tests.helpers import create_account


def user_accounts_after(client: TestClient, after_id: int | None, **params) -> dict:
    if after_id is not None:
        params["after_id"] = after_id
    response = client.get("/accounts", params=params)
    assert response.status_code == 200
    return response.json()


def last_existing_id(connection: Connection) -> int:
    """Start after every account that existed before the test, so other data in
    the database does not affect the results."""
    return connection.scalar(select(Account.id).order_by(Account.id.desc()).limit(1))


def test_lists_user_accounts_with_balances_by_id(
    client: TestClient, connection: Connection
):
    start = last_existing_id(connection)
    alice = create_account(client, "alice", balance_paise=12_345)
    bob = create_account(client, "bob")

    page = user_accounts_after(client, start)

    assert page == {
        "accounts": [
            {"id": alice, "name": "alice", "balance_paise": 12_345},
            {"id": bob, "name": "bob", "balance_paise": 0},
        ],
        "next_after_id": None,
    }


def test_system_accounts_are_never_listed(client: TestClient, connection: Connection):
    create_account(client, "alice", balance_paise=500)
    system_ids = set(
        connection.scalars(select(Account.id).where(Account.account_type == "system"))
    )
    assert len(system_ids) == 10

    listed: list[int] = []
    after_id = None
    while True:
        page = user_accounts_after(client, after_id, limit=200)
        listed += [a["id"] for a in page["accounts"]]
        after_id = page["next_after_id"]
        if after_id is None:
            break

    assert listed == sorted(listed)
    assert not system_ids & set(listed)


def test_keyset_pagination_visits_every_account_once(
    client: TestClient, connection: Connection
):
    start = last_existing_id(connection)
    ids = [create_account(client, f"user-{i}") for i in range(5)]

    first = user_accounts_after(client, start, limit=2)
    second = user_accounts_after(client, first["next_after_id"], limit=2)
    third = user_accounts_after(client, second["next_after_id"], limit=2)

    assert [a["id"] for a in first["accounts"]] == ids[0:2]
    assert first["next_after_id"] == ids[1]
    assert [a["id"] for a in second["accounts"]] == ids[2:4]
    assert second["next_after_id"] == ids[3]
    assert [a["id"] for a in third["accounts"]] == ids[4:5]
    assert third["next_after_id"] is None


def test_exact_page_size_has_no_next_page(client: TestClient, connection: Connection):
    start = last_existing_id(connection)
    create_account(client, "alice")
    create_account(client, "bob")

    page = user_accounts_after(client, start, limit=2)

    assert len(page["accounts"]) == 2
    assert page["next_after_id"] is None


def test_invalid_paging_parameters_are_rejected(client: TestClient):
    for params in (
        {"limit": 0},
        {"limit": 201},
        {"after_id": 0},
        {"after_id": 2**63},
        {"limit": "ten"},
    ):
        assert client.get("/accounts", params=params).status_code == 422, params
