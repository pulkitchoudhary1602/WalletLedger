"""scope idempotency keys per owner account

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "idempotency_keys"
FK = "fk_idempotency_keys_owner_account_id"


def _examples(rows: list[str], total: int) -> str:
    more = f" and {total - len(rows)} more" if total > len(rows) else ""
    return ", ".join(rows) + more


def upgrade() -> None:
    """Upgrade schema. Runs in one transaction."""
    op.add_column(TABLE, sa.Column("owner_account_id", sa.BigInteger(), nullable=True))

    # The owner is the wallet for a deposit (a transfer from a system account)
    # and the sender for a transfer between users.
    op.execute("""
        UPDATE idempotency_keys k
        SET owner_account_id = CASE WHEN source.account_type = 'system'
                                    THEN t.to_account_id
                                    ELSE t.from_account_id END
        FROM transfers t
        JOIN accounts source ON source.id = t.from_account_id
        WHERE t.id = k.transfer_id
    """)
    bind = op.get_bind()
    total = bind.scalar(sa.text(f"SELECT count(*) FROM {TABLE} WHERE owner_account_id IS NULL"))
    if total:
        keys = bind.scalars(sa.text(
            f"SELECT key FROM {TABLE} WHERE owner_account_id IS NULL ORDER BY key LIMIT 10"
        )).all()
        raise RuntimeError(
            f"Cannot upgrade to 0006: {total} idempotency keys have no transfer to take "
            f"an owner from: {_examples(keys, total)}. Delete or fix them, then run "
            "the upgrade again."
        )

    op.alter_column(TABLE, "owner_account_id", nullable=False)
    # Deferred: checked at commit, not when the key is claimed. An immediate
    # check would lock the owner's row FOR KEY SHARE at the claim, before the
    # transfer locks it FOR UPDATE, so two transfers from one account could
    # deadlock. At commit the owner is already locked by this transaction.
    op.create_foreign_key(
        FK, TABLE, "accounts", ["owner_account_id"], ["id"],
        deferrable=True, initially="DEFERRED",
    )
    op.drop_constraint("idempotency_keys_pkey", TABLE, type_="primary")
    op.create_primary_key("idempotency_keys_pkey", TABLE, ["owner_account_id", "key"])


def downgrade() -> None:
    """Downgrade schema.

    The old primary key is the key alone, so it cannot be restored while two
    accounts use the same key.
    """
    bind = op.get_bind()
    total = bind.scalar(sa.text(
        f"SELECT count(*) FROM (SELECT key FROM {TABLE} GROUP BY key HAVING count(*) > 1) d"
    ))
    if total:
        keys = bind.scalars(sa.text(
            f"SELECT key FROM {TABLE} GROUP BY key HAVING count(*) > 1 ORDER BY key LIMIT 10"
        )).all()
        raise RuntimeError(
            f"Cannot downgrade 0006: {total} keys are used by more than one account, so "
            f"the primary key on key alone cannot be restored: {_examples(keys, total)}. "
            "Delete the extra rows first, for example with the cleanup script."
        )
    op.drop_constraint("idempotency_keys_pkey", TABLE, type_="primary")
    op.create_primary_key("idempotency_keys_pkey", TABLE, ["key"])
    op.drop_constraint(FK, TABLE, type_="foreignkey")
    op.drop_column(TABLE, "owner_account_id")
