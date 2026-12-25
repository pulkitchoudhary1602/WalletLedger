"""store balance_after_paise on ledger entries

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TRIGGER = "ledger_entries_append_only"


def upgrade() -> None:
    """Upgrade schema.

    Runs in one transaction. Adding the column locks ledger_entries until the
    commit, so no transfer can write entries while the backfill runs.
    """
    op.add_column(
        "ledger_entries",
        sa.Column("balance_after_paise", sa.BigInteger(), nullable=True),
    )

    # The append-only trigger rejects every UPDATE. Switch it off for the
    # backfill only. If anything fails, the whole migration rolls back,
    # including this.
    op.execute(f"ALTER TABLE ledger_entries DISABLE TRIGGER {TRIGGER}")
    op.execute(
        """
        UPDATE ledger_entries e
        SET balance_after_paise = r.balance_after
        FROM (
            SELECT id,
                   sum(CASE WHEN direction = 'credit' THEN amount_paise
                            ELSE -amount_paise END)
                       OVER (PARTITION BY account_id ORDER BY id) AS balance_after
            FROM ledger_entries
        ) r
        WHERE r.id = e.id
        """
    )
    op.execute(f"ALTER TABLE ledger_entries ENABLE TRIGGER {TRIGGER}")

    op.alter_column("ledger_entries", "balance_after_paise", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("ledger_entries", "balance_after_paise")
    # The trigger was never disabled here; this makes sure of it anyway.
    op.execute(f"ALTER TABLE ledger_entries ENABLE TRIGGER {TRIGGER}")
