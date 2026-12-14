from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, LedgerEntry, Transfer

EXTERNAL_ACCOUNT_NAME = "external"


class WalletError(Exception):
    """A request that breaks a wallet rule. The API returns it as an HTTP error."""

    status_code = 400


class AccountNotFound(WalletError):
    status_code = 404


class SameAccount(WalletError):
    pass


class SystemAccountNotAllowed(WalletError):
    pass


class InsufficientFunds(WalletError):
    status_code = 409


def create_user_account(session: Session, name: str) -> Account:
    account = Account(name=name, account_type="user")
    session.add(account)
    session.commit()
    return account


def get_account(session: Session, account_id: int) -> Account:
    account = session.get(Account, account_id)
    if account is None:
        raise AccountNotFound(f"Account {account_id} not found")
    return account


def deposit(session: Session, account_id: int, amount_paise: int) -> Transfer:
    """Move money into a user account from the 'external' system account."""
    _require_user_account(session, account_id)
    external_id = session.scalars(
        select(Account.id).where(
            Account.account_type == "system", Account.name == EXTERNAL_ACCOUNT_NAME
        )
    ).one()
    return _post_transfer(session, external_id, account_id, amount_paise)


def transfer_between_users(
    session: Session, from_account_id: int, to_account_id: int, amount_paise: int
) -> Transfer:
    _require_user_account(session, from_account_id)
    _require_user_account(session, to_account_id)
    return _post_transfer(session, from_account_id, to_account_id, amount_paise)


def _require_user_account(session: Session, account_id: int) -> None:
    if get_account(session, account_id).account_type != "user":
        raise SystemAccountNotAllowed(f"Account {account_id} is a system account")


def _post_transfer(
    session: Session, from_account_id: int, to_account_id: int, amount_paise: int
) -> Transfer:
    """Record a transfer, its two ledger entries and both new balances, then commit.

    All checks run before the first write. If a write fails, nothing is committed
    and closing the session rolls the transaction back.
    """
    if from_account_id == to_account_id:
        raise SameAccount("Source and destination accounts must be different")

    # NOT CONCURRENCY-SAFE, on purpose. The balances are read without a lock and
    # the new values are computed in Python, so two transfers running at once can
    # read the same balance and one can overwrite the other's update.
    # This is fixed in step 4.
    source = get_account(session, from_account_id)
    destination = get_account(session, to_account_id)

    # System accounts may go negative: 'external' is the source of all deposits.
    if source.account_type == "user" and source.balance_paise < amount_paise:
        raise InsufficientFunds(f"Account {from_account_id} has insufficient funds")

    transfer = Transfer(
        from_account_id=from_account_id,
        to_account_id=to_account_id,
        amount_paise=amount_paise,
    )
    session.add(transfer)
    session.flush()  # assigns transfer.id

    session.add_all(
        [
            LedgerEntry(
                transfer_id=transfer.id,
                account_id=from_account_id,
                direction="debit",
                amount_paise=amount_paise,
            ),
            LedgerEntry(
                transfer_id=transfer.id,
                account_id=to_account_id,
                direction="credit",
                amount_paise=amount_paise,
            ),
        ]
    )
    source.balance_paise = source.balance_paise - amount_paise
    destination.balance_paise = destination.balance_paise + amount_paise
    session.commit()
    return transfer
