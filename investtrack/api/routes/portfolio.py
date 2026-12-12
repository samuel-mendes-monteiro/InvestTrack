"""The Carteira: positions valued at the current quote, and a ticker's price
on a day (to fill in a new operation)."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query
from fastapi import Path as PathParam

from investtrack.api.deps import (
    EventsDep,
    MarketDep,
    PricesDep,
    SessionDep,
    UserDep,
    WalletDep,
)
from investtrack.api.errors import api_error
from investtrack.api.schemas import ErrorOut, PortfolioOut, PortfolioTotals, PositionOut, PriceOut
from investtrack.api.views import (
    active_net,
    active_treasury_net,
    all_incomes,
    list_fixed_income,
    list_treasury,
    received,
)
from investtrack.core.income import net_income_by_ticker
from investtrack.core.portfolio import value_position
from investtrack.storage import repository

router = APIRouter(tags=["portfolio"])


@router.get(
    "/prices/{ticker}",
    responses={404: {"model": ErrorOut, "description": "No price known for that day"}},
)
def price_on(
    ticker: Annotated[str, PathParam(pattern=r"^[A-Za-z0-9]{4,12}$")],
    user: UserDep,
    prices: PricesDep,
    market: MarketDep,
    # B3's history starts in 1986; an earlier day (0001-01-03, say) is a typo,
    # and a week back from it would not even be a date.
    day: Annotated[date | None, Query(alias="date", ge=date(1986, 1, 1))] = None,
) -> PriceOut:
    """Price of a ticker on a day, to fill in a new operation.

    Today (or no date): the current quote. An earlier day: B3's official
    close, or the last one before it on a weekend or holiday. Closes come
    from the history the performance page downloads, which starts at the
    first operation; a day outside it has its B3 file downloaded right here
    (a few hundred KB). 404 only if B3 has no close for it either.
    """
    ticker = ticker.upper()
    today = date.today()
    day = min(day or today, today)
    if day == today:
        quote = prices.get_quote(ticker)
        if quote is not None:
            return PriceOut(ticker=ticker, date=today, price=quote.price, source="QUOTE")

    def known_closes() -> dict[date, Decimal]:
        # A week back covers any weekend plus a holiday.
        closes = market.closes({ticker}, day - timedelta(days=7)).get(ticker, {})
        return {d: c for d, c in closes.items() if d <= day}

    closes = known_closes()
    if not closes:
        market.load_closes_before(ticker, day)
        closes = known_closes()
    if not closes:
        raise api_error(404, "PRICE_NOT_FOUND", LookupError(f"no price for {ticker} on {day}"))
    last = max(closes)
    return PriceOut(ticker=ticker, date=last, price=closes[last], source="CLOSE")


@router.get("/tickers")
def tickers(user: UserDep, market: MarketDep) -> list[str]:
    """Every B3 spot-market ticker traded on the latest day known, sorted.

    For the ticker field's suggestions. The client asks once and filters as
    the user types. Empty only if B3's files can't be downloaded.
    """
    return market.tickers()


@router.get("/portfolio")
def get_portfolio(
    session: SessionDep,
    user: UserDep,
    prices: PricesDep,
    events: EventsDep,
    market: MarketDep,
    background: BackgroundTasks,
    wallet: WalletDep,
) -> PortfolioOut:
    """Positions valued at the current quote, and the totals; one wallet's with `wallet`.

    Average price and realized profit in a wallet come from its own
    operations: a management view, not the tax's average.
    """
    positions: list[PositionOut] = []
    total_invested = Decimal("0")
    total_value: Decimal | None = Decimal("0")
    total_realized = Decimal("0")
    incomes = all_incomes(session, user.id, events, wallet_id=wallet)
    income = net_income_by_ticker(received(incomes))
    pending = sum((i.net for _, i in incomes if i.date > date.today()), Decimal("0"))

    for pos in repository.get_portfolio(session, user.id, events, wallet_id=wallet).values():
        total_realized += pos.realized_profit
        invested = pos.quantity * pos.avg_price
        total_invested += invested

        # Closed positions need no quote: saves an API call per sold-out ticker.
        quote = prices.get_quote(pos.ticker) if pos.quantity > 0 else None

        if quote is None:
            valuation = None
            if pos.quantity > 0:
                total_value = None  # totals would be misleading
        else:
            valuation = value_position(pos, quote.price)
            if total_value is not None:
                total_value += valuation.current_value

        positions.append(
            PositionOut(
                ticker=pos.ticker,
                quantity=pos.quantity,
                avg_price=pos.avg_price,
                realized_profit=pos.realized_profit,
                current_price=quote.price if quote else None,
                price_as_of=quote.as_of if quote else None,
                price_stale=quote.stale if quote else False,
                invested=invested,
                current_value=valuation.current_value if valuation else None,
                result=valuation.result if valuation else None,
                result_pct=valuation.result_pct if valuation else None,
                income=income.get(pos.ticker, Decimal("0")),
            )
        )

    # Fixed income from the CDI history; unknown while some value is.
    investments = list_fixed_income(session, user.id, market, background, wallet_id=wallet)
    fixed_income = active_net(investments)
    # The screen asks again while this is true, instead of keeping old numbers until a reload.
    start = min((f.start for f in investments), default=None)
    titles = list_treasury(session, user.id, market, background, wallet_id=wallet)
    treasury = active_treasury_net(titles)
    syncing = (
        fixed_income is None
        or treasury is None
        or (start is not None and (market.syncing or not market.is_synced(start, prices=False)))
    )

    total_result = None if total_value is None else total_value - total_invested
    total_pct = (
        total_result / total_invested * 100 if total_result is not None and total_invested else None
    )
    return PortfolioOut(
        positions=positions,
        totals=PortfolioTotals(
            invested=total_invested,
            current_value=total_value,
            result=total_result,
            result_pct=total_pct,
            realized_profit=total_realized,
            income=sum(income.values(), Decimal("0")),
            income_pending=pending,
            fixed_income=fixed_income,
            treasury=treasury,
        ),
        syncing=syncing,
    )
