"""Checks that the stored balances, transfers and ledger agree with each other.

Run them in a session from SnapshotSession, so that every check sees the same
REPEATABLE READ snapshot. Each check is one set-based SQL query.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import Reconciliation, ReconciliationCheck, ReconciliationProblem

MAX_IDS = 100

# Checks that return one row per bad record, as a column named id.
ID_CHECKS = {
    # Counts every entry rather than trusting the unique and check constraints.
    "transfer_entries": """
        SELECT t.id
        FROM transfers t
        LEFT JOIN ledger_entries e ON e.transfer_id = t.id
        GROUP BY t.id
        HAVING count(e.id) <> 2
            OR count(*) FILTER (
                WHERE e.direction = 'debit'
                  AND e.account_id = t.from_account_id
                  AND e.amount_paise = t.amount_paise) <> 1
            OR count(*) FILTER (
                WHERE e.direction = 'credit'
                  AND e.account_id = t.to_account_id
                  AND e.amount_paise = t.amount_paise) <> 1
    """,
    "account_balance": """
        SELECT a.id
        FROM accounts a
        LEFT JOIN (
            SELECT account_id,
                   sum(CASE WHEN direction = 'credit' THEN amount_paise
                            ELSE -amount_paise END) AS ledger_balance
            FROM ledger_entries
            GROUP BY account_id
        ) l ON l.account_id = a.id
        WHERE a.balance_paise <> coalesce(l.ledger_balance, 0)
    """,
    # Each entry's stored balance must follow from the previous entry of the same
    # account (0 before the first), and the last one must match the account.
    # Reports entry ids. One wrong value also flags the entry after it.
    "entry_running_balance": """
        SELECT x.id
        FROM (
            SELECT e.id, e.account_id, e.balance_after_paise,
                   coalesce(lag(e.balance_after_paise) OVER w, 0)
                       + CASE WHEN e.direction = 'credit' THEN e.amount_paise
                              ELSE -e.amount_paise END AS expected,
                   lead(e.id) OVER w IS NULL AS is_last
            FROM ledger_entries e
            WINDOW w AS (PARTITION BY e.account_id ORDER BY e.id)
        ) x
        JOIN accounts a ON a.id = x.account_id
        WHERE x.balance_after_paise <> x.expected
           OR (x.is_last AND x.balance_after_paise <> a.balance_paise)
    """,
    "no_negative_user_balance": """
        SELECT id FROM accounts WHERE account_type = 'user' AND balance_paise < 0
    """,
    "idempotency_key_transfer": """
        SELECT k.owner_account_id || ':' || k.key AS id
        FROM idempotency_keys k
        LEFT JOIN transfers t ON t.id = k.transfer_id
        WHERE k.transfer_id IS NOT NULL AND t.id IS NULL
    """,
}


def run_checks(session: Session) -> Reconciliation:
    problems = [_ledger_balanced(session), _balances_sum_to_zero(session)]
    problems += [_id_check(session, name, sql) for name, sql in ID_CHECKS.items()]
    names = ["ledger_balanced", "balances_sum_to_zero", *ID_CHECKS]
    found = {p.check: p for p in problems if p is not None}
    return Reconciliation(
        ok=not found,
        checks=[ReconciliationCheck(name=n, ok=n not in found) for n in names],
        problems=list(found.values()),
    )


def _ledger_balanced(session: Session) -> ReconciliationProblem | None:
    debits, credits = session.execute(
        text("""
            SELECT coalesce(sum(amount_paise) FILTER (WHERE direction = 'debit'), 0),
                   coalesce(sum(amount_paise) FILTER (WHERE direction = 'credit'), 0)
            FROM ledger_entries
        """)
    ).one()
    if debits == credits:
        return None
    detail = f"debits {debits} paise, credits {credits} paise"
    return ReconciliationProblem(check="ledger_balanced", total=1, ids=[], detail=detail)


def _balances_sum_to_zero(session: Session) -> ReconciliationProblem | None:
    total = session.scalar(text("SELECT coalesce(sum(balance_paise), 0) FROM accounts"))
    if total == 0:
        return None
    detail = f"balances sum to {total} paise"
    return ReconciliationProblem(
        check="balances_sum_to_zero", total=1, ids=[], detail=detail
    )


def _id_check(session: Session, name: str, sql: str) -> ReconciliationProblem | None:
    """Run a check query and return its first ids and the total number found."""
    rows = session.execute(
        text(f"""
            SELECT id, count(*) OVER () AS total
            FROM ({sql}) AS bad
            ORDER BY id
            LIMIT :max_ids
        """),
        {"max_ids": MAX_IDS},
    ).all()
    if not rows:
        return None
    return ReconciliationProblem(
        check=name, total=rows[0].total, ids=[row.id for row in rows]
    )
