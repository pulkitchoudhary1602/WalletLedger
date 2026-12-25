"""Delete idempotency keys older than the retry window.

Run from the project root, for example once an hour:

    python -m scripts.cleanup_idempotency_keys [--hours 24] [--dry-run]

Uses the database in app/config.py.
"""

import argparse
import sys
from collections.abc import Callable, Sequence

from sqlalchemy.orm import Session

from app.cleanup import count_expired_keys, delete_expired_keys
from app.db import SessionLocal


def at_least_one_hour(value: str) -> int:
    hours = int(value)
    if hours < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return hours


def main(
    argv: Sequence[str] | None = None,
    session_factory: Callable[[], Session] = SessionLocal,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--hours",
        type=at_least_one_hour,
        default=24,
        help="keep keys newer than this many hours (default 24, at least 1)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print how many keys would be deleted and delete nothing",
    )
    args = parser.parse_args(argv)

    with session_factory() as session:
        if args.dry_run:
            count = count_expired_keys(session, args.hours)
            print(f"Would delete {count} idempotency keys older than {args.hours} hours")
        else:
            count = delete_expired_keys(session, args.hours)
            print(f"Deleted {count} idempotency keys older than {args.hours} hours")
    return 0


if __name__ == "__main__":
    sys.exit(main())
