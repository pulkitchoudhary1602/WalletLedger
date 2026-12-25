from collections.abc import Callable

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)
# For reads that must see one consistent snapshot across several queries.
SnapshotSession = sessionmaker(
    bind=engine.execution_options(
        isolation_level="REPEATABLE READ", postgresql_readonly=True
    )
)


class Base(DeclarativeBase):
    pass


# Endpoints get a session factory, not a session, and open the session with
# `with` inside the endpoint, so its connection goes back to the pool before
# the endpoint returns. A session from a yield dependency would stay open until
# after the response is sent. For sync endpoints FastAPI validates the response
# in a worker thread, so a request would hold its connection while it waits for
# a free thread. Under load, every thread is busy waiting for a connection and
# nothing moves until the pool times out.
#
# These are async only so that FastAPI calls them without using a worker thread.


async def get_session_factory() -> Callable[[], Session]:
    """Opens a session. Closing it rolls back anything uncommitted."""
    return SessionLocal


async def get_snapshot_session_factory() -> Callable[[], Session]:
    """Opens a read-only REPEATABLE READ session."""
    return SnapshotSession
