"""These tests need the database running with migrations applied."""

from collections.abc import Iterator

import pytest
from sqlalchemy import update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.db import engine
from app.models import Account, LedgerEntry, Transfer


@pytest.fixture
def session() -> Iterator[Session]:
    """A session that is never committed, so closing it rolls back all test data."""
    with Session(engine) as session:
        yield session


def test_user_account_cannot_have_negative_balance(session: Session):
    account = Account(name="alice", account_type="user", balance_paise=0)
    session.add(account)
    session.flush()

    account.balance_paise = -1
    with pytest.raises(IntegrityError, match="ck_accounts_user_balance_non_negative"):
        session.flush()


def test_ledger_entry_cannot_be_updated(session: Session):
    sender = Account(name="alice", account_type="user", balance_paise=500)
    receiver = Account(name="bob", account_type="user")
    session.add_all([sender, receiver])
    session.flush()

    transfer = Transfer(
        from_account_id=sender.id, to_account_id=receiver.id, amount_paise=100
    )
    session.add(transfer)
    session.flush()

    entry = LedgerEntry(
        transfer_id=transfer.id,
        account_id=sender.id,
        direction="debit",
        amount_paise=100,
        balance_after_paise=400,
    )
    session.add(entry)
    session.flush()

    with pytest.raises(DBAPIError, match="append-only: UPDATE is not allowed"):
        session.execute(
            update(LedgerEntry)
            .where(LedgerEntry.id == entry.id)
            .values(amount_paise=200)
        )
