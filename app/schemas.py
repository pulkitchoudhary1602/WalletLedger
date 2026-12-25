from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_BIGINT = 2**63 - 1
MAX_AMOUNT_PAISE = 1_000_000_000  # 1 crore rupees per transfer

# Strict: "100", 10.5 and 100.0 are all rejected rather than converted.
AmountPaise = Annotated[int, Field(strict=True, gt=0, le=MAX_AMOUNT_PAISE)]
BodyAccountId = Annotated[int, Field(strict=True, ge=1, le=MAX_BIGINT)]
# The pattern excludes NUL, which PostgreSQL text cannot store.
AccountName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"
    ),
]


class AccountCreate(BaseModel):
    name: AccountName


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    balance_paise: int


class AccountPage(BaseModel):
    accounts: list[AccountOut]
    # Pass as after_id to get the next page. None on the last page.
    next_after_id: int | None


class DepositCreate(BaseModel):
    amount_paise: AmountPaise


class TransferCreate(BaseModel):
    from_account_id: BodyAccountId
    to_account_id: BodyAccountId
    amount_paise: AmountPaise


class StatementEntry(BaseModel):
    id: int
    transfer_id: int
    direction: str
    amount_paise: int
    created_at: datetime
    counterparty_account_id: int
    balance_after_paise: int


class Statement(BaseModel):
    balance_paise: int
    entries: list[StatementEntry]
    # Pass as after_id to get the next page. None on the last page.
    next_after_id: int | None


class ReconciliationCheck(BaseModel):
    name: str
    ok: bool


class ReconciliationProblem(BaseModel):
    check: str
    total: int  # how many records failed; ids lists at most the first 100
    ids: list[int | str]  # idempotency keys are reported as 'owner:key'
    detail: str | None = None


class Reconciliation(BaseModel):
    ok: bool
    checks: list[ReconciliationCheck]
    problems: list[ReconciliationProblem]


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_account_id: int
    to_account_id: int
    amount_paise: int
    created_at: datetime
