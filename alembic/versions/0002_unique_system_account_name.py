"""unique system account names

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(
        "uq_accounts_system_name",
        "accounts",
        ["name"],
        unique=True,
        postgresql_where=sa.text("account_type = 'system'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_accounts_system_name", table_name="accounts")
