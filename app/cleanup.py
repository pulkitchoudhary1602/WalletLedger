"""Delete idempotency keys once their retry window has passed.

A key protects against duplicate transfers only while it exists. After it is
deleted, a request with the same key is treated as new and moves money again.
The transfers and ledger entries themselves are never deleted.
"""

from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import IdempotencyKey

DEFAULT_BATCH_SIZE = 1000

# FOR UPDATE SKIP LOCKED lets two cleanup runs work side by side without
# waiting for each other or deleting the same rows.
_DELETE_BATCH = text("""
    DELETE FROM idempotency_keys
    WHERE (owner_account_id, key) IN (
        SELECT owner_account_id, key FROM idempotency_keys
        WHERE created_at < :cutoff
        LIMIT :batch_size
        FOR UPDATE SKIP LOCKED
    )
""")


def delete_expired_keys(
    session: Session, retention_hours: int, batch_size: int = DEFAULT_BATCH_SIZE
) -> int:
    """Delete keys older than retention_hours in batches, committing each batch.

    Returns the number of keys deleted.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    # One cutoff for the whole run, so keys that expire meanwhile wait for the
    # next run instead of keeping this one going.
    cutoff = _cutoff(session, retention_hours)
    total = 0
    while True:
        deleted = session.execute(
            _DELETE_BATCH, {"cutoff": cutoff, "batch_size": batch_size}
        ).rowcount
        session.commit()  # short transactions: no long-held locks
        total += deleted
        if deleted < batch_size:
            return total


def count_expired_keys(session: Session, retention_hours: int) -> int:
    """How many keys delete_expired_keys would delete now. Deletes nothing."""
    cutoff = _cutoff(session, retention_hours)
    return session.scalar(
        select(func.count()).where(IdempotencyKey.created_at < cutoff)
    )


def _cutoff(session: Session, retention_hours: int) -> datetime:
    """now() minus the retention, by the database clock, not the Python one."""
    if retention_hours < 1:
        raise ValueError("retention_hours must be at least 1")
    return session.scalar(
        select(func.now() - func.make_interval(0, 0, 0, 0, retention_hours))
    )
