"""Tesouro Direto: purchases, sales, and the titles on sale for the form."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query, status

from investtrack.api.deps import (
    MarketDep,
    SessionDep,
    TodayDep,
    UserDep,
    WalletDep,
    check_wallet,
)
from investtrack.api.errors import api_error
from investtrack.api.schemas import (
    ErrorOut,
    IssuerCnpjIn,
    PastDate,
    TreasuryChangesOut,
    TreasuryCreate,
    TreasuryHistoryOut,
    TreasuryOut,
    TreasuryPricePoint,
    TreasurySaleIn,
    TreasuryTitleOut,
    WalletTargetIn,
)
from investtrack.api.views import list_treasury, sync_treasury
from investtrack.core.treasury import (
    Sale,
    SaleTooLargeError,
    Title,
    TitleKind,
    Treasury,
    price_changes,
)
from investtrack.storage import treasury as repo
from investtrack.storage.market_data import MarketDataSource

router = APIRouter(prefix="/treasury", tags=["tesouro"])

NOT_FOUND = {404: {"model": ErrorOut, "description": "Not found"}}
INVALID = {422: {"model": ErrorOut, "description": "Invalid data, or more units than held"}}


def to_domain(payload: TreasuryCreate) -> Treasury:
    return Treasury(
        Title(payload.kind, payload.maturity), payload.start, payload.quantity, payload.unit_price
    )


def rate_on(market: MarketDataSource, title: Title, day: date):
    """The Tesouro's rate for the title on the purchase day, if the file has it."""
    quote = market.treasury_quote(title, day)
    return quote.rate_buy if quote else None


def one(session, user_id, market, background, investment_id: int) -> TreasuryOut:
    """A purchase valued like the list values it (with all the others, for the Selic custody)."""
    found = [
        t for t in list_treasury(session, user_id, market, background) if t.id == investment_id
    ]
    return found[0]


@router.get("/titles")
def titles(
    user: UserDep,  # only logged-in users
    market: MarketDep,
    background: BackgroundTasks,
    day: Annotated[PastDate, Query(description="Purchase day; the last one with prices before it")],
) -> list[TreasuryTitleOut]:
    """Titles on sale on that day, with their price and rate, to pre-fill the form."""
    sync_treasury(market, day, background)
    result = []
    for title in market.treasury_titles(day):
        quote = market.treasury_quote(title, day)
        if quote is None or quote.pu_buy is None:
            continue
        result.append(
            TreasuryTitleOut(
                kind=title.kind,
                maturity=title.maturity,
                label=title.label,
                pu_buy=quote.pu_buy,
                rate_buy=quote.rate_buy,
            )
        )
    return result


@router.get("/history")
def history(
    user: UserDep,  # only logged-in users
    market: MarketDep,
    kind: TitleKind,
    maturity: date,
    since: date,
    today: TodayDep,
) -> TreasuryHistoryOut:
    """One title's buy-back price since a day, and how it moved in a day, 30 days and a year."""
    title = Title(kind, maturity)
    # The changes look a year back whatever `since` is: one query from then.
    start = min(since, today - timedelta(days=400))
    rows = market.treasury_history(title, start)
    points = [(r.day, r.pu_sell) for r in rows]
    return TreasuryHistoryOut(
        label=title.label,
        points=[
            TreasuryPricePoint(date=r.day, pu_sell=r.pu_sell, rate_sell=r.rate_sell)
            for r in rows
            if r.day >= since
        ],
        changes=TreasuryChangesOut(**price_changes(points)),
    )


@router.get("")
def get_treasury(
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
    wallet: WalletDep,
) -> list[TreasuryOut]:
    """Each purchase valued at the last buy-back price published."""
    return list_treasury(session, user.id, market, background, wallet_id=wallet)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorOut, "description": "Wallet not found"}, **INVALID},
)
def create_treasury(
    payload: TreasuryCreate,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        investment = to_domain(payload)
    except ValueError as e:
        raise api_error(422, "INVALID_TREASURY", e) from e
    rate = rate_on(market, investment.title, investment.start)
    record = repo.add_treasury(session, user.id, investment, rate, bucket=bucket)
    return one(session, user.id, market, background, record.id)


@router.put("/{investment_id}", responses={**NOT_FOUND, **INVALID})
def update_treasury(
    investment_id: int,
    payload: TreasuryCreate,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    """Edit a purchase. Its sales stay, and must still fit; its wallet stays too."""
    try:
        edited = to_domain(payload)
        rate = rate_on(market, edited.title, edited.start)
        repo.update_treasury(session, user.id, investment_id, edited, rate)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
    except SaleTooLargeError as e:
        raise api_error(422, "SALE_TOO_LARGE", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_TREASURY", e) from e
    return one(session, user.id, market, background, investment_id)


@router.post(
    "/{investment_id}/sales",
    status_code=status.HTTP_201_CREATED,
    responses={**NOT_FOUND, **INVALID},
)
def add_sale(
    investment_id: int,
    payload: TreasurySaleIn,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    """Sell units back to the Tesouro; the rest keeps running."""
    try:
        sale = Sale(payload.date, payload.quantity, payload.unit_price)
        repo.add_treasury_sale(session, user.id, investment_id, sale)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
    except SaleTooLargeError as e:
        raise api_error(422, "SALE_TOO_LARGE", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_TREASURY_SALE", e) from e
    return one(session, user.id, market, background, investment_id)


@router.delete("/{investment_id}/sales/{sale_id}", responses=NOT_FOUND)
def delete_sale(
    investment_id: int,
    sale_id: int,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    try:
        repo.delete_treasury_sale(session, user.id, investment_id, sale_id)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
    except repo.TreasurySaleNotFoundError as e:
        raise api_error(404, "TREASURY_SALE_NOT_FOUND", e) from e
    return one(session, user.id, market, background, investment_id)


@router.put(
    "/{investment_id}/cnpj",
    responses={**NOT_FOUND, 422: {"model": ErrorOut, "description": "Invalid CNPJ"}},
)
def set_broker_cnpj(
    investment_id: int,
    payload: IssuerCnpjIn,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    """The broker's CNPJ, typed in the IRPF report (never asked when adding)."""
    try:
        repo.set_broker_cnpj(session, user.id, investment_id, payload.cnpj)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
    except ValueError as e:
        raise api_error(422, "INVALID_CNPJ", e) from e
    return one(session, user.id, market, background, investment_id)


@router.put(
    "/{investment_id}/wallet",
    responses={404: {"model": ErrorOut, "description": "Purchase or wallet not found"}},
)
def move_treasury(
    investment_id: int,
    payload: WalletTargetIn,
    session: SessionDep,
    user: UserDep,
    market: MarketDep,
    background: BackgroundTasks,
) -> TreasuryOut:
    """Move a purchase to another wallet (or Geral). Always allowed."""
    bucket = check_wallet(session, user.id, payload.wallet_id)
    try:
        repo.move_treasury(session, user.id, investment_id, bucket)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
    return one(session, user.id, market, background, investment_id)


@router.delete("/{investment_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_treasury(investment_id: int, session: SessionDep, user: UserDep) -> None:
    try:
        repo.delete_treasury(session, user.id, investment_id)
    except repo.TreasuryNotFoundError as e:
        raise api_error(404, "TREASURY_NOT_FOUND", e) from e
