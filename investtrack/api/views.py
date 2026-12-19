"""What more than one route needs: domain objects turned into response
schemas, and the reads shared by several pages (income, fixed income,
what a portfolio is worth now).

`wallet_id` scopes a read to one goal wallet; None is everything.
"""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from investtrack.api.schemas import (
    CouponOut,
    FixedIncomeOut,
    IncomeOut,
    OperationOut,
    PartialRedemptionOut,
    TreasuryOut,
    TreasurySaleOut,
    UserOut,
)
from investtrack.core.fixed_income import FixedIncome, is_estimated, partial_valuations, value_on
from investtrack.core.income import Income
from investtrack.core.portfolio import value_position
from investtrack.core.treasury import (
    Coupon,
    Prices,
    Title,
    Treasury,
    TreasuryValuation,
    coupons,
    maturity_value,
    sale_valuations,
    status,
    valuations,
)
from investtrack.storage import repository
from investtrack.storage import treasury as treasury_repo
from investtrack.storage.auth import as_utc
from investtrack.storage.events import EventSource
from investtrack.storage.market_data import CDI, IBOV, IPCA, IPCA_SINCE, MarketDataSource
from investtrack.storage.models import IncomeRecord, OperationRecord, TreasuryRecord, User
from investtrack.storage.prices import PriceProvider

# --- conversions -------------------------------------------------------------


def user_out(user: User) -> UserOut:
    # SQLite drops the timezone; the API always answers in UTC.
    return UserOut(id=user.id, email=user.email, created_at=as_utc(user.created_at))


def operation_out(record: OperationRecord) -> OperationOut:
    return OperationOut(
        id=record.id,
        ticker=record.asset.ticker,
        op_type=record.op_type,
        date=record.date,
        quantity=record.quantity,
        price=record.price,
        fees=record.fees,
        wallet_id=record.wallet_id,
    )


def income_out(record: IncomeRecord | None, income: Income) -> IncomeOut:
    """`record` is the manual entry; None for income computed from B3's events."""
    return IncomeOut(
        id=record.id if record else None,
        source=income.source,
        ticker=income.ticker,
        income_type=income.income_type,
        date=income.date,
        pending=income.date > date.today(),
        amount=income.amount,
        tax=income.tax,
        net=income.net,
        record_date=income.record_date,
        quantity=income.quantity,
        rate=income.rate,
        wallet_id=record.wallet_id if record else None,
    )


def fixed_income_out(
    record, investment: FixedIncome, days: list[date], cdi: dict, ipca: dict
) -> FixedIncomeOut:
    last_day = days[-1] if days else None
    if investment.redeemed_on:
        status = "REDEEMED"
    elif last_day is not None and investment.maturity <= last_day:
        status = "MATURED"
    else:
        status = "ACTIVE"
    valuation = value_on(investment, investment.end, days, cdi, ipca) if days else None
    withdrawals = [
        PartialRedemptionOut(
            id=r.id,
            date=r.date,
            gross=r.gross,
            iof=v.iof if v else None,
            ir=v.ir if v else None,
            net=v.net if v else None,
        )
        # Both lists are sorted by date: the record's by its order_by, the
        # domain's in FixedIncome itself (same-day ties keep the record order).
        for r, v in zip(
            record.partial_redemptions, partial_valuations(investment, days, cdi, ipca), strict=True
        )
    ]
    return FixedIncomeOut(
        id=record.id,
        name=investment.name,
        product=investment.product,
        indexer=investment.indexer,
        rate=investment.rate,
        start=investment.start,
        maturity=investment.maturity,
        amount=investment.amount,
        redeemed_on=investment.redeemed_on,
        partial_redemptions=withdrawals,
        principal=valuation.principal if valuation else investment.amount,
        status=status,
        as_of=valuation.day if valuation else None,
        estimated=is_estimated(investment, valuation.day, ipca) if valuation else False,
        gross=valuation.gross if valuation else None,
        iof=valuation.iof if valuation else None,
        ir=valuation.ir if valuation else None,
        net=valuation.net if valuation else None,
        gross_return=valuation.gross_return if valuation else None,
        issuer_cnpj=record.issuer_cnpj,
        wallet_id=record.wallet_id,
    )


# --- shared reads ------------------------------------------------------------


def all_incomes(
    session: Session, user_id: int, events: EventSource, *, wallet_id: int | None = None
) -> list[tuple[IncomeRecord | None, Income]]:
    """Manual entries (with their record) and computed income, by payment date."""
    manual = [
        (r, repository.income_to_domain(r))
        for r in repository.list_incomes(session, user_id, wallet_id=wallet_id)
    ]
    computed = [
        (None, i)
        for i in repository.computed_incomes(session, user_id, events, wallet_id=wallet_id)
    ]
    return sorted(manual + computed, key=lambda pair: (pair[1].date, pair[1].ticker))


def received(incomes: list[tuple[IncomeRecord | None, Income]]) -> list[Income]:
    today = date.today()
    return [i for _, i in incomes if i.date <= today]


def business_days(market: MarketDataSource, start: date) -> tuple[list[date], dict, dict]:
    """Business days until the last close, and the CDI and IPCA since `start`.

    The CDI has a rate only on business days, but is published a day late;
    the Ibovespa adds the last trading day, whose value needs only the rates
    of the days before it.
    """
    # From a little before `start`, so the list always holds the last business
    # day before it: an investment applied after that day (today, on a weekend)
    # is then known to be new, not missing its history.
    since = start - timedelta(days=15)
    cdi = market.series(CDI, since)
    ibov = market.series(IBOV, since)
    days = sorted(d for d in set(cdi) | set(ibov) if d <= market.last_day())
    # All of it (a few hundred numbers): when the start month isn't published
    # yet, its estimate comes from a month before the start.
    ipca = market.series(IPCA, IPCA_SINCE)
    return days, cdi, ipca


def sync_market_data(market: MarketDataSource, start: date, background: BackgroundTasks) -> None:
    """Download the CDI and IPCA missing from `start` after the response is sent.

    Only the benchmarks: fixed income needs no share prices, and asking for
    them from an old CDB's start would download years of B3 files for nothing.
    """
    if not market.syncing and not market.is_synced(start, prices=False):
        background.add_task(market.sync, start, prices=False)


def list_fixed_income(
    session: Session,
    user_id: int,
    market: MarketDataSource,
    background: BackgroundTasks,
    *,
    wallet_id: int | None = None,
) -> list[FixedIncomeOut]:
    records = repository.list_fixed_income(session, user_id, wallet_id=wallet_id)
    if not records:
        return []
    start = min(r.start for r in records)
    sync_market_data(market, start, background)
    days, cdi, ipca = business_days(market, start)
    return [
        fixed_income_out(r, repository.fixed_income_to_domain(r), days, cdi, ipca) for r in records
    ]


def sync_treasury(market: MarketDataSource, start: date, background: BackgroundTasks) -> None:
    """Download the Tesouro prices (and the IPCA, for coupons) after the response.
    Not skipped while a price sync runs: the Tesouro file has its own lock."""
    if not market.is_synced(start, prices=False, treasury=True):
        background.add_task(market.sync, start, prices=False, treasury=True)


def treasury_prices(market: MarketDataSource, records: list[TreasuryRecord]) -> Prices:
    """Prices of the titles held, from a little before the first purchase, and the IPCA."""
    titles = {Title(r.kind, r.maturity) for r in records}
    since = min(r.start for r in records) - timedelta(days=15)
    return Prices(market.treasury_prices(titles, since), market.series(IPCA, IPCA_SINCE))


def treasury_out(
    record: TreasuryRecord,
    investment: Treasury,
    valuation: TreasuryValuation | None,
    sold: list[TreasuryValuation],
    paid: list[Coupon],
    prices: Prices,
    today: date,
) -> TreasuryOut:
    held = investment.held_on(today)
    v = valuation
    return TreasuryOut(
        id=record.id,
        kind=investment.title.kind,
        maturity=investment.title.maturity,
        label=investment.title.label,
        start=investment.start,
        quantity=investment.quantity,
        unit_price=investment.unit_price,
        rate=record.rate,
        held=held,
        status=status(investment, today),
        as_of=v.day if v else None,
        principal=held * investment.unit_price,
        gross=v.gross if v else None,
        custody=v.custody if v else None,
        iof=v.iof if v else None,
        ir=v.ir if v else None,
        net=v.net if v else None,
        gross_return=v.gross_return if v and v.principal else None,
        maturity_value=maturity_value(investment, today),
        price=v.gross / v.quantity if v and v.quantity else None,
        sales=[
            TreasurySaleOut(
                id=r.id,
                date=r.date,
                quantity=r.quantity,
                unit_price=r.unit_price,
                gross=s.gross,
                custody=s.custody,
                iof=s.iof,
                ir=s.ir,
                net=s.net,
            )
            # Both sorted by date (same-day ties keep the record order).
            for r, s in zip(record.sales, sold, strict=True)
        ],
        coupons=[
            CouponOut(
                date=c.day,
                quantity=c.quantity,
                gross=c.gross,
                ir=c.ir,
                net=c.net,
                estimated=c.estimated,
            )
            for c in paid
        ],
        broker_cnpj=record.broker_cnpj,
        wallet_id=record.wallet_id,
    )


def list_treasury(
    session: Session,
    user_id: int,
    market: MarketDataSource,
    background: BackgroundTasks,
    *,
    wallet_id: int | None = None,
) -> list[TreasuryOut]:
    """Each purchase valued today.

    Valued with all of the user's purchases, even in a wallet: the Selic
    custody exemption is on the investor's total.
    """
    records = treasury_repo.list_treasury(session, user_id)
    if not records:
        return []
    sync_treasury(market, min(r.start for r in records), background)
    prices = treasury_prices(market, records)
    today = date.today()
    investments = {r.id: treasury_repo.treasury_to_domain(r) for r in records}
    values = valuations(investments, prices, today)
    sold = sale_valuations(investments, prices)
    paid = coupons(investments, prices, today)
    return [
        treasury_out(
            r,
            investments[r.id],
            values[r.id],
            sold[r.id],
            [c for c in paid if c.key == r.id],
            prices,
            today,
        )
        for r in records
        if wallet_id is None or r.wallet_id == wallet_id
    ]


def active_treasury_net(titles: list[TreasuryOut]) -> Decimal | None:
    """Net value of the Tesouro titles still held; None while one is unknown."""
    active = [t for t in titles if t.status == "ACTIVE"]
    if any(t.net is None for t in active):
        return None
    return sum((t.net for t in active), Decimal("0"))


def active_net(investments: list[FixedIncomeOut]) -> Decimal | None:
    """Net value of the fixed income still invested.

    None while a value is unknown (the history is still downloading):
    leaving that investment out would show a smaller net worth as if it
    were right.
    """
    active = [f for f in investments if f.status == "ACTIVE"]
    if any(f.net is None for f in active):
        return None
    return sum((f.net for f in active), Decimal("0"))


def current_value(
    session: Session,
    user_id: int,
    prices: PriceProvider,
    events: EventSource,
    market: MarketDataSource,
    background: BackgroundTasks,
    wallet_id: int | None,
) -> Decimal | None:
    """Open positions at the current quote plus active fixed income and Tesouro, net:
    the net worth the Carteira shows. None if any of it is unknown."""
    total = Decimal("0")
    for pos in repository.get_portfolio(session, user_id, events, wallet_id=wallet_id).values():
        if pos.quantity > 0:
            quote = prices.get_quote(pos.ticker)
            if quote is None:
                return None
            total += value_position(pos, quote.price).current_value
    fixed = active_net(list_fixed_income(session, user_id, market, background, wallet_id=wallet_id))
    treasury = active_treasury_net(
        list_treasury(session, user_id, market, background, wallet_id=wallet_id)
    )
    if fixed is None or treasury is None:
        return None
    return total + fixed + treasury
