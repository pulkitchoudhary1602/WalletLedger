"""Request helpers shared by the API tests."""

from uuid import uuid4

from fastapi.testclient import TestClient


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
