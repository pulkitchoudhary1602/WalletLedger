"""Run a whole database operation again when PostgreSQL asks for a retry.

Only errors that mean "this transaction lost a race, try again" are retried.
Business errors and constraint violations would fail the same way again.
"""

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

T = TypeVar("T")

MAX_ATTEMPTS = 3
RETRYABLE_SQLSTATES = {
    "40P01": "deadlock_detected",
    "40001": "serialization_failure",
}
_sleep = time.sleep  # replaced in tests


class RetryableError(Exception):
    """Raised by the application for a race that a fresh attempt can resolve."""

    reason = "retryable"


class RetriesExhausted(Exception):
    """Every attempt failed with a retryable error. The API returns 503."""


def retry_reason(exc: Exception) -> str | None:
    """Why exc is worth retrying, or None if it is not."""
    if isinstance(exc, RetryableError):
        return exc.reason
    if isinstance(exc, DBAPIError):
        return RETRYABLE_SQLSTATES.get(getattr(exc.orig, "sqlstate", None))
    return None


def run_with_retry(session: Session, name: str, operation: Callable[[], T]) -> T:
    """Call operation(), which must do its own commit, up to MAX_ATTEMPTS times.

    Before each new attempt the session is rolled back and emptied, so the
    attempt starts from nothing. In the tests the session works inside a
    savepoint, and the rollback goes back to that savepoint.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return operation()
        except Exception as exc:
            reason = retry_reason(exc)
            if reason is None:
                raise
            session.rollback()
            session.expunge_all()
            if attempt == MAX_ATTEMPTS:
                logger.warning(
                    "%s failed after %d attempts, last error: %s",
                    name, attempt, reason,
                )
                raise RetriesExhausted(f"{name} failed after {attempt} attempts") from exc
            logger.warning(
                "Retrying %s after attempt %d of %d failed: %s",
                name, attempt, MAX_ATTEMPTS, reason,
            )
            # Randomised, so that colliding requests do not collide again.
            _sleep(random.uniform(0.01, 0.05) * attempt)
    raise AssertionError("unreachable")
