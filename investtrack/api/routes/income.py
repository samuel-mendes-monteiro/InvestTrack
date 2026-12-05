"""Income (proventos): computed from B3 events, plus manual entries."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from investtrack.api.deps import EventsDep, SessionDep, UserDep, WalletDep, check_wallet
from investtrack.api.errors import api_error
from investtrack.api.schemas import (
    ErrorOut,
    IncomeCreate,
    IncomeOut,
    MonthlyIncomeOut,
    WalletTargetIn,
)
from investtrack.api.views import all_incomes, income_out, received
from investtrack.core.income import Income, IncomeWithoutPositionError, monthly_income
from investtrack.storage import repository

router = APIRouter(prefix="/income", tags=["income"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorOut, "description": "Wallet not found"},
        422: {
            "model": ErrorOut,
            "description": "Invalid data, or ticker not bought by then in that wallet",
        },
    },
)
def create_income(payload: IncomeCreate, session: SessionDep, user: UserDep) -> IncomeOut:
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        income = Income(
            ticker=payload.ticker,
            income_type=payload.income_type,
            date=payload.date,
            amount=payload.amount,
            tax=payload.tax,
        )
        record = repository.add_income(session, user.id, income, bucket=bucket)
    except IncomeWithoutPositionError as e:  # before ValueError: it is a subclass
        raise api_error(422, "INCOME_WITHOUT_POSITION", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_INCOME", e) from e
    return income_out(record, repository.income_to_domain(record))


@router.get("")
def list_income(
    session: SessionDep,
    user: UserDep,
    events: EventsDep,
    wallet: WalletDep,
    ticker: Annotated[str | None, Query(description="Filter by ticker")] = None,
    year: Annotated[int | None, Query(description="Filter by payment year")] = None,
) -> list[IncomeOut]:
    """Computed income from B3 events plus manual entries, including pending ones."""
    ticker = ticker.strip().upper() if ticker else None
    return [
        income_out(record, income)
        for record, income in all_incomes(session, user.id, events, wallet_id=wallet)
        if (ticker is None or income.ticker == ticker)
        and (year is None or income.date.year == year)
    ]


@router.get("/monthly")
def income_per_month(
    session: SessionDep,
    user: UserDep,
    events: EventsDep,
    wallet: WalletDep,
    year: Annotated[int | None, Query(description="Only this year")] = None,
) -> list[MonthlyIncomeOut]:
    """Income already received, per month. Pending income is not included."""
    incomes = [
        i
        for i in received(all_incomes(session, user.id, events, wallet_id=wallet))
        if year in (None, i.date.year)
    ]
    return [MonthlyIncomeOut(**vars(m)) for m in monthly_income(incomes)]


@router.delete(
    "/{income_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorOut, "description": "Income not found"}},
)
def delete_income(income_id: int, session: SessionDep, user: UserDep) -> None:
    try:
        repository.delete_income(session, user.id, income_id)
    except repository.IncomeNotFoundError as e:
        raise api_error(404, "INCOME_NOT_FOUND", e) from e


@router.put(
    "/{income_id}/wallet",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"model": ErrorOut, "description": "Income or wallet not found"},
        422: {"model": ErrorOut, "description": "That wallet hadn't bought the ticker by then"},
    },
)
def move_income(
    income_id: int, payload: WalletTargetIn, session: SessionDep, user: UserDep
) -> None:
    """Move a manual entry to another wallet (or Geral)."""
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        repository.move_income(session, user.id, income_id, bucket)
    except repository.IncomeNotFoundError as e:
        raise api_error(404, "INCOME_NOT_FOUND", e) from e
    except IncomeWithoutPositionError as e:
        raise api_error(422, "INCOME_WITHOUT_POSITION", e) from e
