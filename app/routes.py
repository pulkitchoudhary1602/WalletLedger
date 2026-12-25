from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import reconciliation, services
from app.db import get_session, get_snapshot_session
from app.models import Account, IdempotencyKey
from app.schemas import (
    MAX_BIGINT,
    AccountCreate,
    AccountOut,
    DepositCreate,
    Reconciliation,
    Statement,
    TransferCreate,
    TransferOut,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]
PathAccountId = Annotated[int, Path(ge=1, le=MAX_BIGINT)]
IdempotencyKeyHeader = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255)
]


def stored_response(record: IdempotencyKey) -> JSONResponse:
    return JSONResponse(status_code=record.response_status, content=record.response_body)


@router.post(
    "/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED
)
def create_account(body: AccountCreate, session: SessionDep) -> Account:
    return services.create_user_account(session, body.name)


@router.get("/accounts/{account_id}", response_model=AccountOut)
def read_account(account_id: PathAccountId, session: SessionDep) -> Account:
    return services.get_account(session, account_id)


@router.get("/accounts/{account_id}/statement", response_model=Statement)
def read_statement(
    account_id: PathAccountId,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    after_id: Annotated[int | None, Query(ge=1, le=MAX_BIGINT)] = None,
) -> Statement:
    return services.get_statement(session, account_id, limit, after_id)


@router.get("/reconciliation", response_model=Reconciliation)
def reconcile(
    session: Annotated[Session, Depends(get_snapshot_session)],
) -> Reconciliation:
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
    session: SessionDep,
) -> JSONResponse:
    record = services.deposit(session, idempotency_key, account_id, body.amount_paise)
    return stored_response(record)


@router.post(
    "/transfers", response_model=TransferOut, status_code=status.HTTP_201_CREATED
)
def create_transfer(
    body: TransferCreate, idempotency_key: IdempotencyKeyHeader, session: SessionDep
) -> JSONResponse:
    record = services.transfer_between_users(
        session,
        idempotency_key,
        body.from_account_id,
        body.to_account_id,
        body.amount_paise,
    )
    return stored_response(record)
