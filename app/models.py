from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# All money columns hold integer paise.


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "account_type IN ('user', 'system')", name="ck_accounts_account_type"
        ),
        CheckConstraint(
            "account_type = 'system' OR balance_paise >= 0",
            name="ck_accounts_user_balance_non_negative",
        ),
        Index(
            "uq_accounts_system_name",
            "name",
            unique=True,
            postgresql_where=text("account_type = 'system'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    account_type: Mapped[str] = mapped_column(Text)
    balance_paise: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_transfers_amount_positive"),
        CheckConstraint(
            "from_account_id <> to_account_id", name="ck_transfers_distinct_accounts"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    from_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    to_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LedgerEntry(Base):
    """Append-only: a database trigger rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('debit', 'credit')", name="ck_ledger_entries_direction"
        ),
        CheckConstraint("amount_paise > 0", name="ck_ledger_entries_amount_positive"),
        UniqueConstraint(
            "transfer_id", "direction", name="uq_ledger_entries_transfer_id_direction"
        ),
        Index("ix_ledger_entries_account_id_id", "account_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfers.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    direction: Mapped[str] = mapped_column(Text)
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    # The account's balance just after this entry.
    balance_after_paise: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    # For deleting expired keys: see app/cleanup.py.
    __table_args__ = (Index("ix_idempotency_keys_created_at", "created_at"),)

    # A key belongs to an account: the sender of a transfer, the wallet of a
    # deposit. The same key string can be used by different accounts.
    # The foreign key is checked at commit; see migration 0006 for why.
    owner_account_id: Mapped[int] = mapped_column(
        ForeignKey(
            "accounts.id",
            name="fk_idempotency_keys_owner_account_id",
            deferrable=True,
            initially="DEFERRED",
        ),
        primary_key=True,
    )
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    request_hash: Mapped[str] = mapped_column(Text)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id"))
    response_status: Mapped[int | None]
    # none_as_null: store Python None as SQL NULL, not as a JSON null.
    response_body: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
