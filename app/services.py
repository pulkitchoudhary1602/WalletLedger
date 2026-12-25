import hashlib
import json

from sqlalchemy import BigInteger, case, cast, func, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Account, IdempotencyKey, LedgerEntry, Transfer
from app.retry import RetryableError, run_with_retry
from app.schemas import Statement, StatementEntry, TransferOut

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


class IdempotencyKeyReused(WalletError):
    status_code = 422


class KeyDeletedDuringClaim(RetryableError):
    """The key existed when claimed but was gone when read back.

    The cleanup script deleted it in between. A new attempt can claim it.
    """

    reason = "idempotency key deleted during claim"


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


def get_statement(
    session: Session, account_id: int, limit: int, after_id: int | None
) -> Statement:
    """Return up to `limit` ledger entries with id > after_id, oldest first.

    One SQL statement reads the page and the current balance, so both come from
    the same snapshot even if a transfer commits meanwhile.
    """
    signed_amount = case(
        (LedgerEntry.direction == "credit", LedgerEntry.amount_paise),
        else_=-LedgerEntry.amount_paise,
    )
    history = (
        select(
            LedgerEntry.id,
            LedgerEntry.transfer_id,
            LedgerEntry.direction,
            LedgerEntry.amount_paise,
            LedgerEntry.created_at,
            case(
                (LedgerEntry.direction == "debit", Transfer.to_account_id),
                else_=Transfer.from_account_id,
            ).label("counterparty_account_id"),
            # Running total over the account's whole history, so the balance is
            # right on every page. SUM of BIGINT is NUMERIC in PostgreSQL, so cast.
            cast(func.sum(signed_amount).over(order_by=LedgerEntry.id), BigInteger)
            .label("balance_after_paise"),
        )
        .join(Transfer, Transfer.id == LedgerEntry.transfer_id)
        .where(LedgerEntry.account_id == account_id)
        .subquery()
    )
    # Filter after the window has run, so earlier entries still count. One extra
    # row tells us whether there is another page.
    page = select(history)
    if after_id is not None:
        page = page.where(history.c.id > after_id)
    page = page.order_by(history.c.id).limit(limit + 1).subquery()

    # LEFT JOIN, so an account with no entries in the page still returns its row.
    rows = session.execute(
        select(Account.balance_paise, page)
        .select_from(Account)
        .outerjoin(page, true())
        .where(Account.id == account_id)
        .order_by(page.c.id)
    ).all()
    if not rows:
        raise AccountNotFound(f"Account {account_id} not found")

    entries = [
        StatementEntry.model_validate(row._mapping)
        for row in rows
        if row.id is not None
    ]
    has_more = len(entries) > limit
    entries = entries[:limit]
    return Statement(
        balance_paise=rows[0].balance_paise,
        entries=entries,
        next_after_id=entries[-1].id if has_more else None,
    )


# deposit() and transfer_between_users() run in one transaction, committed once at
# the end. They return the saved idempotency record, which holds the response. If
# anything raises, nothing is committed and closing the session rolls it all back,
# including the key, so the client can retry with the same key.


def deposit(
    session: Session, idempotency_key: str, account_id: int, amount_paise: int
) -> IdempotencyKey:
    """Move money into a user account from the 'external' system account."""
    return run_with_retry(
        session,
        "deposit",
        lambda: _deposit_once(session, idempotency_key, account_id, amount_paise),
    )


def transfer_between_users(
    session: Session,
    idempotency_key: str,
    from_account_id: int,
    to_account_id: int,
    amount_paise: int,
) -> IdempotencyKey:
    return run_with_retry(
        session,
        "transfer",
        lambda: _transfer_once(
            session, idempotency_key, from_account_id, to_account_id, amount_paise
        ),
    )


# One attempt each: claim the key, lock, transfer, save the response, commit.


def _deposit_once(
    session: Session, idempotency_key: str, account_id: int, amount_paise: int
) -> IdempotencyKey:
    request_hash = _hash_request(
        "deposit", account_id=account_id, amount_paise=amount_paise
    )
    record = _claim_key(session, idempotency_key, request_hash)
    if record.response_status is not None:
        return record

    _require_user_account(session, account_id)
    external_id = session.scalars(
        select(Account.id).where(
            Account.account_type == "system", Account.name == EXTERNAL_ACCOUNT_NAME
        )
    ).one()
    transfer = _post_transfer(session, external_id, account_id, amount_paise)
    return _save_response_and_commit(session, record, transfer)


def _transfer_once(
    session: Session,
    idempotency_key: str,
    from_account_id: int,
    to_account_id: int,
    amount_paise: int,
) -> IdempotencyKey:
    request_hash = _hash_request(
        "transfer",
        from_account_id=from_account_id,
        to_account_id=to_account_id,
        amount_paise=amount_paise,
    )
    record = _claim_key(session, idempotency_key, request_hash)
    if record.response_status is not None:
        return record

    _require_user_account(session, from_account_id)
    _require_user_account(session, to_account_id)
    transfer = _post_transfer(session, from_account_id, to_account_id, amount_paise)
    return _save_response_and_commit(session, record, transfer)


def _hash_request(endpoint: str, **params: int) -> str:
    canonical = json.dumps({"endpoint": endpoint, **params}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _claim_key(session: Session, key: str, request_hash: str) -> IdempotencyKey:
    """Claim a new key, or return the record of the request that already used it.

    A newly claimed record has no response yet. A record from an earlier request
    always has one, because the key and the response are committed together.
    """
    # If another transaction has claimed this key but not finished, this waits for
    # it: after a commit nothing is inserted, after a rollback this claim succeeds.
    claimed = session.scalars(
        insert(IdempotencyKey)
        .values(key=key, request_hash=request_hash)
        .on_conflict_do_nothing(index_elements=[IdempotencyKey.key])
        .returning(IdempotencyKey)
    ).one_or_none()
    if claimed is not None:
        return claimed

    existing = session.scalars(
        select(IdempotencyKey).where(IdempotencyKey.key == key)
    ).one_or_none()
    if existing is None:
        raise KeyDeletedDuringClaim()
    if existing.request_hash != request_hash:
        raise IdempotencyKeyReused(
            "Idempotency-Key was already used for a different request"
        )
    return existing


def _save_response_and_commit(
    session: Session, record: IdempotencyKey, transfer: Transfer
) -> IdempotencyKey:
    record.transfer_id = transfer.id
    record.response_status = 201
    record.response_body = TransferOut.model_validate(transfer).model_dump(mode="json")
    session.commit()
    # Read the body back as JSONB stored it, so that the first response and every
    # replay are identical, including the order of the fields.
    session.refresh(record)
    return record


def _require_user_account(session: Session, account_id: int) -> None:
    if get_account(session, account_id).account_type != "user":
        raise SystemAccountNotAllowed(f"Account {account_id} is a system account")


def _lock_accounts(session: Session, *account_ids: int) -> dict[int, Account]:
    """Lock the account rows until the transaction ends and return them by id."""
    accounts = {}
    # Always lock in ascending id order. If A->B and B->A locked in their own
    # order, each could hold one row while waiting for the other: a deadlock.
    for account_id in sorted(account_ids):
        account = session.scalars(
            select(Account)
            .where(Account.id == account_id)
            .with_for_update()
            # The session may have loaded this account before the lock was held.
            # Without this, it would keep that old balance.
            .execution_options(populate_existing=True)
        ).one_or_none()
        if account is None:
            raise AccountNotFound(f"Account {account_id} not found")
        accounts[account_id] = account
    return accounts


def _post_transfer(
    session: Session, from_account_id: int, to_account_id: int, amount_paise: int
) -> Transfer:
    """Record a transfer, its two ledger entries and both new balances.

    The caller commits.
    """
    if from_account_id == to_account_id:
        raise SameAccount("Source and destination accounts must be different")

    # Lock before checking funds or writing anything. Other transfers on these
    # accounts wait here until this one commits, so the balances read below
    # cannot change before the new ones are saved.
    accounts = _lock_accounts(session, from_account_id, to_account_id)
    source = accounts[from_account_id]
    destination = accounts[to_account_id]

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
    return transfer
