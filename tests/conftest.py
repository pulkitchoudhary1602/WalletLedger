"""Fixtures for tests that use the database.

Each test runs inside one outer transaction that is always rolled back. The
service's commits only release savepoints inside it, so no data is left behind.
"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.db import engine, get_session_factory, get_snapshot_session_factory
from app.main import app


@pytest.fixture
def connection() -> Iterator[Connection]:
    with engine.connect() as connection:
        outer = connection.begin()
        yield connection
        outer.rollback()


@pytest.fixture
def client(connection: Connection) -> Iterator[TestClient]:
    def new_session() -> Session:
        return Session(connection, join_transaction_mode="create_savepoint")

    async def override_factory() -> Callable[[], Session]:
        return new_session

    # Requests share the test's connection, so they see its uncommitted data. The
    # reconciliation endpoint therefore runs in this transaction, not a fresh
    # REPEATABLE READ one.
    app.dependency_overrides[get_session_factory] = override_factory
    app.dependency_overrides[get_snapshot_session_factory] = override_factory
    yield TestClient(app)
    app.dependency_overrides.clear()
