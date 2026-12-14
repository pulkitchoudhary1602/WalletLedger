"""create ledger tables

Revision ID: 0001
Revises:
Create Date: 2026-12-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("account_type", sa.Text(), nullable=False),
        sa.Column(
            "balance_paise", sa.BigInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "account_type IN ('user', 'system')", name="ck_accounts_account_type"
        ),
        sa.CheckConstraint(
            "account_type = 'system' OR balance_paise >= 0",
            name="ck_accounts_user_balance_non_negative",
        ),
    )

    op.create_table(
        "transfers",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "from_account_id",
            sa.BigInteger(),
            sa.ForeignKey("accounts.id"),
            nullable=False,
        ),
        sa.Column(
            "to_account_id",
            sa.BigInteger(),
            sa.ForeignKey("accounts.id"),
            nullable=False,
        ),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_transfers_amount_positive"),
        sa.CheckConstraint(
            "from_account_id <> to_account_id", name="ck_transfers_distinct_accounts"
        ),
    )

    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column(
            "transfer_id",
            sa.BigInteger(),
            sa.ForeignKey("transfers.id"),
            nullable=False,
        ),
        sa.Column(
            "account_id", sa.BigInteger(), sa.ForeignKey("accounts.id"), nullable=False
        ),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "direction IN ('debit', 'credit')", name="ck_ledger_entries_direction"
        ),
        sa.CheckConstraint(
            "amount_paise > 0", name="ck_ledger_entries_amount_positive"
        ),
        sa.UniqueConstraint(
            "transfer_id", "direction", name="uq_ledger_entries_transfer_id_direction"
        ),
    )
    op.create_index(
        "ix_ledger_entries_account_id_id", "ledger_entries", ["account_id", "id"]
    )

    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column(
            "transfer_id", sa.BigInteger(), sa.ForeignKey("transfers.id"), nullable=True
        ),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_body", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.execute(
        """
        CREATE FUNCTION reject_ledger_entries_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'ledger_entries is append-only: % is not allowed', TG_OP;
        END;
        $$
        """
    )
    # Statement level, because TRUNCATE does not support row-level triggers.
    op.execute(
        """
        CREATE TRIGGER ledger_entries_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON ledger_entries
        FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_entries_change()
        """
    )

    op.execute("INSERT INTO accounts (name, account_type) VALUES ('external', 'system')")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("idempotency_keys")
    # Dropping the table also drops its index and trigger, but not the function.
    op.drop_table("ledger_entries")
    op.execute("DROP FUNCTION reject_ledger_entries_change()")
    op.drop_table("transfers")
    op.drop_table("accounts")
