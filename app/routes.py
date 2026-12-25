from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import reconciliation, services
from app.db import get_session_factory, get_snapshot_session_factory
from app.models import IdempotencyKey
from app.schemas import (
    MAX_BIGINT,
    AccountCreate,
    AccountOut,
    AccountPage,
    DepositCreate,
    Reconciliation,
    Statement,
    TransferCreate,
    TransferOut,
)

router = APIRouter()

# Each endpoint opens its session with `with`, so the connection is returned
# before the endpoint returns. See app/db.py for why.
NewSession = Annotated[Callable[[], Session], Depends(get_session_factory)]
NewSnapshotSession = Annotated[
    Callable[[], Session], Depends(get_snapshot_session_factory)
]
PathAccountId = Annotated[int, Path(ge=1, le=MAX_BIGINT)]
IdempotencyKeyHeader = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255)
]


def stored_response(record: IdempotencyKey) -> JSONResponse:
    return JSONResponse(status_code=record.response_status, content=record.response_body)


@router.post(
    "/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED
)
def create_account(body: AccountCreate, new_session: NewSession) -> AccountOut:
    with new_session() as session:
        account = services.create_user_account(session, body.name)
        return AccountOut.model_validate(account)


@router.get("/accounts", response_model=AccountPage)
def list_accounts(
    new_session: NewSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_id: Annotated[int | None, Query(ge=1, le=MAX_BIGINT)] = None,
) -> AccountPage:
    """User accounts only, by id. System accounts are never listed."""
    with new_session() as session:
        accounts, next_after_id = services.list_user_accounts(
            session, limit, after_id
        )
        return AccountPage(
            accounts=[AccountOut.model_validate(a) for a in accounts],
            next_after_id=next_after_id,
        )


@router.get("/accounts/{account_id}", response_model=AccountOut)
def read_account(account_id: PathAccountId, new_session: NewSession) -> AccountOut:
    with new_session() as session:
        return AccountOut.model_validate(services.get_account(session, account_id))


@router.get("/accounts/{account_id}/statement", response_model=Statement)
def read_statement(
    account_id: PathAccountId,
    new_session: NewSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_id: Annotated[int | None, Query(ge=1, le=MAX_BIGINT)] = None,
) -> Statement:
    with new_session() as session:
        return services.get_statement(session, account_id, limit, after_id)


@router.get("/reconciliation", response_model=Reconciliation)
def reconcile(new_session: NewSnapshotSession) -> Reconciliation:
    with new_session() as session:
        return reconciliation.run_checks(session)


@router.post(
    "/accounts/{account_id}/deposits",
    response_model=TransferOut,
    status_code=status.HTTP_201_CREATED,
)
def create_deposit(
    account_id: PathAccountId,
    body: DepositCreate,
    idempotency_key: IdempotencyKeyHeader,
    new_session: NewSession,
) -> JSONResponse:
    with new_session() as session:
        record = services.deposit(
            session, idempotency_key, account_id, body.amount_paise
        )
        return stored_response(record)


@router.post(
    "/transfers", response_model=TransferOut, status_code=status.HTTP_201_CREATED
)
def create_transfer(
    body: TransferCreate, idempotency_key: IdempotencyKeyHeader, new_session: NewSession
) -> JSONResponse:
    with new_session() as session:
        record = services.transfer_between_users(
            session,
            idempotency_key,
            body.from_account_id,
            body.to_account_id,
            body.amount_paise,
        )
        return stored_response(record)
