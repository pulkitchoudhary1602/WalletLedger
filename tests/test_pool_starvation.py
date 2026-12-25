"""Regression test: more requests than worker threads and connections must queue,
not deadlock.

Before the fix, a request kept its database connection until after its response
was sent, and FastAPI needs a worker thread to validate a sync endpoint's
response. With every thread busy waiting for a connection, nobody could finish,
and requests failed when the pool timed out. Here the app gets 1 connection and
1 worker thread, which turns that stall into a quick, certain failure.

It needs the database running with migrations applied. It only reads.
"""

from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import anyio.to_thread
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import DATABASE_URL
from app.main import app
from app.models import Account

REQUESTS = 8


@pytest.fixture
def one_connection_pool(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    engine = create_engine(DATABASE_URL, pool_size=1, max_overflow=0, pool_timeout=1)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine))
    yield engine
    engine.dispose()


def one_worker_thread() -> None:
    anyio.to_thread.current_default_thread_limiter().total_tokens = 1


def test_reads_queue_instead_of_timing_out(one_connection_pool: Engine):
    with one_connection_pool.connect() as connection:
        account_id = connection.scalar(
            select(Account.id).where(Account.account_type == "system").limit(1)
        )
    barrier = Barrier(REQUESTS)

    with TestClient(app, raise_server_exceptions=False) as client:
        client.portal.call(one_worker_thread)

        def read(_: int) -> int:
            barrier.wait()
            return client.get(f"/accounts/{account_id}").status_code

        with ThreadPoolExecutor(REQUESTS) as pool:
            statuses = Counter(pool.map(read, range(REQUESTS)))

    assert statuses == {200: REQUESTS}
