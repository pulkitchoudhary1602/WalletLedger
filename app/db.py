from collections.abc import Iterator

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


def get_session() -> Iterator[Session]:
    """One session per request. Closing it rolls back anything uncommitted."""
    with SessionLocal() as session:
        yield session


def get_snapshot_session() -> Iterator[Session]:
    """A read-only REPEATABLE READ session for one request."""
    with SnapshotSession() as session:
        yield session
