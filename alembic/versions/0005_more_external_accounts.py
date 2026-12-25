"""add system accounts external-2 to external-10

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAMES = [f"external-{n}" for n in range(2, 11)]


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        sa.text(
            "INSERT INTO accounts (name, account_type) "
            "SELECT unnest(CAST(:names AS text[])), 'system'"
        ).bindparams(names=NAMES)
    )


def downgrade() -> None:
    """Downgrade schema.

    Deletes the nine accounts only while they are unused, because deleting a
    used one would break the ledger.
    """
    in_use = op.get_bind().scalars(
        sa.text("""
            SELECT a.name FROM accounts a
            WHERE a.account_type = 'system' AND a.name = ANY(:names)
              AND (a.balance_paise <> 0
                   OR EXISTS (SELECT 1 FROM ledger_entries e WHERE e.account_id = a.id))
            ORDER BY a.id
        """),
        {"names": NAMES},
    ).all()
    if in_use:
        raise RuntimeError(
            "Cannot downgrade 0005: these system accounts have a balance or ledger "
            f"entries and cannot be deleted: {', '.join(in_use)}"
        )
    op.execute(
        sa.text(
            "DELETE FROM accounts WHERE account_type = 'system' AND name = ANY(:names)"
        ).bindparams(names=NAMES)
    )
