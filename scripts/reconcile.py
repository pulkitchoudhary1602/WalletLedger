"""Run the reconciliation checks against the database in app/config.py.

Run from the project root:

    python -m scripts.reconcile

Prints the report as JSON. Exits with 0 if every check passes, otherwise 1.
"""

import sys

from app.db import SnapshotSession
from app.reconciliation import run_checks


def main() -> int:
    with SnapshotSession() as session:
        report = run_checks(session)
    print(report.model_dump_json(indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
