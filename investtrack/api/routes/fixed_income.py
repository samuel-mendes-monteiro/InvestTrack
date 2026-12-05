"""Fixed income (CDB, LCI, LCA): investments, redemptions and withdrawals."""

from fastapi import APIRouter, BackgroundTasks, status

from investtrack.api.deps import MarketDep, SessionDep, UserDep, WalletDep, check_wallet
from investtrack.api.errors import api_error
from investtrack.api.schemas import (
    ErrorOut,
    FixedIncomeCreate,
    FixedIncomeOut,
    IssuerCnpjIn,
    PartialRedemptionIn,
    RedeemIn,
    WalletTargetIn,
)
from investtrack.api.views import (
    business_days,
    fixed_income_out,
    list_fixed_income,
    sync_market_data,
)
from investtrack.core.fixed_income import FixedIncome, PartialRedemption, RedemptionTooLargeError
from investtrack.storage import repository
from investtrack.storage.market_data import MarketDataSource
from investtrack.storage.models import FixedIncomeRecord

router = APIRouter(prefix="/fixed-income", tags=["fixed income"])

NOT_FOUND = {404: {"model": ErrorOut, "description": "Not found"}}


def to_domain(payload: FixedIncomeCreate) -> FixedIncome:
    return FixedIncome(**payload.model_dump(exclude={"wallet_id"}))


def valued(record: FixedIncomeRecord, market: MarketDataSource) -> FixedIncomeOut:
    """A stored investment, valued with the market data from its start."""
    days, cdi, ipca = business_days(market, record.start)
    return fixed_income_out(record, repository.fixed_income_to_domain(record), days, cdi, ipca)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorOut, "description": "Wallet not found"},
        422: {"model": ErrorOut, "description": "Invalid data"},
    },
)
def create_fixed_income(
    payload: FixedIncomeCreate,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> FixedIncomeOut:
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        investment = to_domain(payload)
    except ValueError as e:
        raise api_error(422, "INVALID_FIXED_INCOME", e) from e
    record = repository.add_fixed_income(session, user.id, investment, bucket=bucket)
    sync_market_data(market, investment.start, background)
    days, cdi, ipca = business_days(market, investment.start)
    return fixed_income_out(record, investment, days, cdi, ipca)


@router.put(
    "/{investment_id}",
    responses={
        **NOT_FOUND,
        422: {
            "model": ErrorOut,
            "description": "Invalid data, or a withdrawal no longer fits the investment",
        },
    },
)
def update_fixed_income(
    investment_id: int,
    payload: FixedIncomeCreate,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> FixedIncomeOut:
    """Edit an investment. Its redemption and withdrawals stay, and must still fit.

    Its wallet stays too: `PUT /fixed-income/{id}/wallet` moves it.
    """
    try:
        edited = to_domain(payload)
        days, cdi, ipca = business_days(market, edited.start)
        record = repository.update_fixed_income(
            session, user.id, investment_id, edited, days, cdi, ipca
        )
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    except RedemptionTooLargeError as e:
        raise api_error(422, "REDEMPTION_TOO_LARGE", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_FIXED_INCOME", e) from e
    sync_market_data(market, record.start, background)
    return fixed_income_out(record, repository.fixed_income_to_domain(record), days, cdi, ipca)


@router.get("")
def get_fixed_income(
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
    wallet: WalletDep,
) -> list[FixedIncomeOut]:
    """Each investment valued at its last day (today, redemption or maturity)."""
    return list_fixed_income(session, user.id, market, background, wallet_id=wallet)


@router.put(
    "/{investment_id}/redemption",
    responses={
        **NOT_FOUND,
        422: {"model": ErrorOut, "description": "Date outside the investment period"},
    },
)
def redeem_fixed_income(
    investment_id: int, payload: RedeemIn, session: SessionDep, user: UserDep, market: MarketDep
) -> FixedIncomeOut:
    """Early redemption (the whole investment), or null to undo it."""
    try:
        record = repository.redeem_fixed_income(
            session, user.id, investment_id, payload.redeemed_on
        )
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_FIXED_INCOME", e) from e
    return valued(record, market)


@router.put(
    "/{investment_id}/cnpj",
    responses={**NOT_FOUND, 422: {"model": ErrorOut, "description": "Invalid CNPJ"}},
)
def set_issuer_cnpj(
    investment_id: int, payload: IssuerCnpjIn, session: SessionDep, user: UserDep, market: MarketDep
) -> FixedIncomeOut:
    """The issuing bank's CNPJ, typed in the IRPF report (never asked when adding)."""
    try:
        repository.set_issuer_cnpj(session, user.id, investment_id, payload.cnpj)
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_CNPJ", e) from e
    return valued(repository.get_fixed_income(session, user.id, investment_id), market)


@router.put(
    "/{investment_id}/wallet",
    responses={404: {"model": ErrorOut, "description": "Investment or wallet not found"}},
)
def move_fixed_income(
    investment_id: int,
    payload: WalletTargetIn,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
) -> FixedIncomeOut:
    """Move an investment to another wallet (or Geral). Always allowed."""
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        repository.move_fixed_income(session, user.id, investment_id, bucket)
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    return valued(repository.get_fixed_income(session, user.id, investment_id), market)


@router.post(
    "/{investment_id}/partial-redemptions",
    status_code=status.HTTP_201_CREATED,
    responses={
        **NOT_FOUND,
        422: {
            "model": ErrorOut,
            "description": "Outside the period, value not known, or more than there is",
        },
    },
)
def add_partial_redemption(
    investment_id: int,
    payload: PartialRedemptionIn,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
) -> FixedIncomeOut:
    """Withdraw part of the money; the rest keeps running."""
    try:
        redemption = PartialRedemption(payload.date, payload.gross)
        record = repository.get_fixed_income(session, user.id, investment_id)
        days, cdi, ipca = business_days(market, record.start)
        record = repository.add_partial_redemption(
            session, user.id, investment_id, redemption, days, cdi, ipca
        )
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    except RedemptionTooLargeError as e:
        raise api_error(422, "REDEMPTION_TOO_LARGE", e) from e
    except repository.ValueNotKnownError as e:
        raise api_error(422, "VALUE_NOT_KNOWN", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_PARTIAL_REDEMPTION", e) from e
    return fixed_income_out(record, repository.fixed_income_to_domain(record), days, cdi, ipca)


@router.delete("/{investment_id}/partial-redemptions/{redemption_id}", responses=NOT_FOUND)
def delete_partial_redemption(
    investment_id: int,
    redemption_id: int,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
) -> FixedIncomeOut:
    try:
        record = repository.delete_partial_redemption(
            session, user.id, investment_id, redemption_id
        )
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
    except repository.PartialRedemptionNotFoundError as e:
        raise api_error(404, "PARTIAL_REDEMPTION_NOT_FOUND", e) from e
    return valued(record, market)


@router.delete("/{investment_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_fixed_income(investment_id: int, session: SessionDep, user: UserDep) -> None:
    try:
        repository.delete_fixed_income(session, user.id, investment_id)
    except repository.FixedIncomeNotFoundError as e:
        raise api_error(404, "FIXED_INCOME_NOT_FOUND", e) from e
