"""The annual income tax declaration (IRPF) and the CNPJ corrections it needs.

One endpoint composes the whole declaration, so every section comes from
the same moment and they agree with each other (and with the monthly page,
whose calculation it reuses). Nothing here is stored but the corrections.
"""

from collections import defaultdict
from datetime import date

from fastapi import APIRouter, BackgroundTasks, status

from investtrack.api.deps import (
    EventsDep,
    IssuersDep,
    MarketDep,
    SessionDep,
    TodayDep,
    UserDep,
)
from investtrack.api.errors import api_error
from investtrack.api.routes.tax import Year, calculated_months, cents, month_warnings
from investtrack.api.schemas import (
    AssetItemOut,
    CnpjIn,
    CnpjOut,
    DeclarationOut,
    DeclarationWarningOut,
    ErrorOut,
    FixedIncomeItemOut,
    IncomeLineOut,
    TaxWarning,
    VariableIncomeMonthOut,
)
from investtrack.api.views import (
    all_incomes,
    business_days,
    sync_market_data,
    sync_treasury,
    treasury_prices,
)
from investtrack.core import irpf
from investtrack.core.cnpj import is_valid_cnpj, normalize_cnpj
from investtrack.core.fixed_income import FixedIncome
from investtrack.core.income import Income
from investtrack.core.portfolio import (
    AppliedStockEvent,
    Operation,
    OpType,
    StockEventType,
    applied_stock_events,
)
from investtrack.core.tax import TaxClass, TaxMonth
from investtrack.storage import repository
from investtrack.storage import treasury as treasury_repo
from investtrack.storage.models import DarfPaymentRecord

router = APIRouter(prefix="/tax", tags=["tax"])

# A ticker never has more characters than the column that stores it.
MAX_TICKER = 12


@router.get(
    "/{year}/declaration",
    responses={422: {"model": ErrorOut, "description": "The year has not started yet"}},
)
def declaration(
    year: Year,
    session: SessionDep,
    user: UserDep,
    events: EventsDep,
    issuers: IssuersDep,
    market: MarketDep,
    background: BackgroundTasks,
    today: TodayDep,
) -> DeclarationOut:
    """Bens e Direitos, the income sheets and Renda Variável of `year`.

    The current year is a preview: everything up to today. A year not
    started yet has nothing to declare (its "31/12" values would be today's).
    """
    if year > today.year:
        raise api_error(422, "YEAR_NOT_STARTED", ValueError(f"{year} has not started yet"))
    last_day = date(year, 12, 31)
    end = min(last_day, today)
    classes = repository.tax_classes(session, user.id)
    issuers.ensure(classes)  # before reading the CNPJs; B3 failing never fails this
    cnpj_of = repository.cnpjs(session, user.id)
    corrected = set(repository.cnpj_overrides(session, user.id))
    payer_of = {ticker: cnpj for ticker, cnpj in cnpj_of.items() if cnpj}
    names = repository.asset_names(session, classes)

    operations, stock = repository.operations_and_stock_events(session, user.id, events)
    assets = irpf.asset_items(operations, stock, classes, year, end)

    records = repository.list_fixed_income(session, user.id)
    investments = {r.id: repository.fixed_income_to_domain(r) for r in records}
    bank_of = {r.id: r.issuer_cnpj for r in records if r.issuer_cnpj}
    fixed_items: list[irpf.FixedIncomeItem] = []
    redemptions: list[irpf.Redemption] = []
    if records:
        start = min(r.start for r in records)
        sync_market_data(market, start, background)
        days, cdi, ipca = business_days(market, start)
        fixed_items = irpf.fixed_income_items(investments, year, end, days, cdi, ipca)
        redemptions = irpf.redemptions(investments, year, end, days, cdi, ipca)

    # Tesouro joins fixed income with keys -id (see irpf.treasury_items).
    bought = treasury_repo.list_treasury(session, user.id)
    titles = {r.id: treasury_repo.treasury_to_domain(r) for r in bought}
    bank_of |= {-r.id: r.broker_cnpj for r in bought if r.broker_cnpj}
    if bought:
        sync_treasury(market, min(r.start for r in bought), background)
        prices = treasury_prices(market, bought)
        fixed_items += irpf.treasury_items(titles, year, end, prices)
        redemptions += irpf.treasury_redemptions(titles, year, end, prices)

    # The core filters by calendar year only: what comes after `end` (a
    # preview's future) is left out here.
    incomes = [i for _, i in all_incomes(session, user.id, events) if i.date <= end]
    bonuses = [a for a in applied_stock_events(operations, stock) if a.event.record_date <= end]

    months = calculated_months(session, user.id, events, year, today)
    payments = repository.darf_payments(session, user.id)
    exempt = irpf.exempt_stock_gains(months, classes, year)
    lines, review = irpf.income_lines(
        incomes, classes, payer_of, bonuses, redemptions, bank_of, exempt, year
    )
    paid = {month: p.amount for month, p in payments.items()}
    rows = irpf.variable_income(months, classes, paid, year)

    line_names = _LineNames(names, investments, {k: t.title.label for k, t in titles.items()})
    income_out = [(line.line, _income_line_out(line, line_names, corrected)) for line in lines]
    warnings = [
        *_missing_cnpj(
            assets, cnpj_of, [out for _, out in income_out], fixed_items, redemptions, bank_of
        ),
        *_income_maybe_missing(session, operations, assets, year, end),
        *_large_dividends(incomes, classes, payer_of, year),
    ]
    if review:
        warnings.append(DeclarationWarningOut(code="INCOME_TO_REVIEW", tickers=review))
    warnings += _bonus_cost_missing(bonuses, assets)
    warnings += _before_start(rows, operations, year, end)
    warnings += _monthly(months, payments, year)

    return DeclarationOut(
        year=year,
        partial=end < last_day,
        end=end,
        codes_year=irpf.CODES_YEAR,
        assets=[
            AssetItemOut(
                **vars(a),
                cnpj=cnpj_of.get(a.ticker),
                cnpj_corrected=a.ticker in corrected,
                name=names.get(a.ticker),
            )
            for a in assets
        ],
        fixed_income=[_fixed_item_out(i, bank_of) for i in fixed_items if i.key > 0],
        treasury=[_fixed_item_out(i, bank_of) for i in fixed_items if i.key < 0],
        isentos=[out for line, out in income_out if line in irpf.ISENTOS],
        exclusiva=[out for line, out in income_out if line in irpf.EXCLUSIVA],
        variable_income=[_variable_income_out(row) for row in rows],
        warnings=warnings,
    )


def _fixed_item_out(item: irpf.FixedIncomeItem, bank_of: dict[int, str]) -> FixedIncomeItemOut:
    return FixedIncomeItemOut(
        id=abs(item.key),  # Tesouro's keys are -id
        name=item.name,
        product=item.product,
        group=item.group,
        code=item.code,
        value_before=item.value_before,
        value=item.value,
        estimated=item.estimated,
        cnpj=bank_of.get(item.key),
    )


class _LineNames:
    """Who an income line is from, in words: the asset's name, or the investment's."""

    def __init__(
        self,
        names: dict[str, str],
        investments: dict[int, FixedIncome],
        titles: dict[int, str],
    ):
        self._names = names
        self._investments = investments
        self._titles = titles

    def of(self, line: irpf.IncomeLine) -> str | None:
        if line.tickers:
            return self._names.get(line.tickers[0])
        if line.fixed_income:  # a bank: named after its first investment on the line
            key = line.fixed_income[0]
            return self._investments[key].name if key > 0 else self._titles[-key]
        return None  # line 20: no single payer


def _income_line_out(
    line: irpf.IncomeLine, names: _LineNames, corrected: set[str]
) -> IncomeLineOut:
    return IncomeLineOut(
        line=line.line.value,
        # The payer is a ticker or "fixed:<id>" when the CNPJ is unknown.
        cnpj=line.payer if is_valid_cnpj(line.payer) else None,
        # The page edits a line's CNPJ through its first ticker.
        cnpj_corrected=bool(line.tickers) and line.tickers[0] in corrected,
        name=names.of(line),
        tickers=list(line.tickers),
        fixed_income_ids=[k for k in line.fixed_income if k > 0],
        treasury_ids=[-k for k in line.fixed_income if k < 0],
        amount=line.amount,
    )


def _variable_income_out(row: irpf.VariableIncomeMonth) -> VariableIncomeMonthOut:
    """FII's IRRF and tax paid are rounded as the rounded total minus the
    rounded Comum, so the two screens of the program add up to the monthly page."""
    paid = row.comum_paid is not None and row.fii_paid is not None
    return VariableIncomeMonthOut(
        month=row.month,
        calculated=row.calculated,
        comum_result=row.comum_result,
        fii_result=row.fii_result,
        comum_irrf=cents(row.comum_irrf),
        fii_irrf=cents(row.comum_irrf + row.fii_irrf) - cents(row.comum_irrf),
        comum_paid=cents(row.comum_paid) if paid else None,
        fii_paid=cents(row.comum_paid + row.fii_paid) - cents(row.comum_paid) if paid else None,
        comum_loss_before=row.comum_loss_before,
        fii_loss_before=row.fii_loss_before,
    )


def _missing_cnpj(
    assets: list[irpf.AssetItem],
    cnpj_of: dict[str, str | None],
    lines: list[IncomeLineOut],
    fixed_items: list[irpf.FixedIncomeItem],
    redemptions: list[irpf.Redemption],
    bank_of: dict[int, str],
) -> list[DeclarationWarningOut]:
    """Assets and paying sources the declaration asks a CNPJ for and that have none."""
    tickers = {a.ticker for a in assets if not cnpj_of.get(a.ticker)}
    tickers |= {t for line in lines if line.cnpj is None for t in line.tickers}
    ids = {i.key for i in fixed_items} | {r.key for r in redemptions}
    missing_ids = sorted(k for k in ids if k not in bank_of)
    if not tickers and not missing_ids:
        return []
    return [
        DeclarationWarningOut(
            code="MISSING_CNPJ",
            tickers=sorted(tickers),
            fixed_income_ids=[k for k in missing_ids if k > 0],
            treasury_ids=sorted(-k for k in missing_ids if k < 0),
        )
    ]


def _bonus_cost_missing(
    bonuses: list[AppliedStockEvent], assets: list[irpf.AssetItem]
) -> list[DeclarationWarningOut]:
    """Held positions with a bonus whose attributed cost was never typed.

    Without it the bonus shares go into Bens e Direitos at zero cost and line
    18 (bonificações em ações) is left out: the numbers would be silently
    wrong. `bonuses` already stops at `end`.
    """
    held = {a.ticker for a in assets if a.quantity_before > 0 or a.quantity > 0}
    tickers = sorted(
        {
            b.event.ticker
            for b in bonuses
            if b.event.event_type is StockEventType.BONUS
            and not b.event.unit_cost
            and b.event.ticker in held
        }
    )
    return [DeclarationWarningOut(code="BONUS_COST_MISSING", tickers=tickers)] if tickers else []


def _income_maybe_missing(
    session: SessionDep,
    operations: list[Operation],
    assets: list[irpf.AssetItem],
    year: int,
    end: date,
) -> list[DeclarationWarningOut]:
    """Tickers held in the year since before B3's income history reaches."""
    first = date(year, 1, 1)
    first_held = {a.ticker: first for a in assets if a.quantity_before > 0}
    for op in operations:
        if op.op_type is OpType.BUY and first <= op.date <= end:
            first_held[op.ticker] = min(first_held.get(op.ticker, op.date), op.date)
    synced = {t: at.date() for t, at in repository.first_synced(session, first_held).items()}
    tickers = irpf.possibly_missing_income(first_held, synced)
    return [DeclarationWarningOut(code="INCOME_MAYBE_MISSING", tickers=tickers)] if tickers else []


def _large_dividends(
    incomes: list[Income], classes: dict[str, TaxClass], payer_of: dict[str, str], year: int
) -> list[DeclarationWarningOut]:
    """Lei 15.270/2025: one warning per payer, with the months above the limit."""
    by_payer: dict[str, list[date]] = defaultdict(list)
    for payer, month in irpf.large_dividend_payers(incomes, classes, payer_of, year):
        by_payer[payer].append(month)
    return [
        DeclarationWarningOut(
            code="LARGE_DIVIDENDS",
            tickers=sorted(t for t in classes if payer_of.get(t, t) == payer),
            months=months,
        )
        for payer, months in by_payer.items()
    ]


def _before_start(
    rows: list[irpf.VariableIncomeMonth], operations: list[Operation], year: int, end: date
) -> list[DeclarationWarningOut]:
    """Months of the year left blank because the calculation starts later.

    Only when the year has something to calculate: a year without sales has
    nothing missing. Months after `end` (a preview's future) don't count.
    """
    sold = any(op.op_type is OpType.SELL and op.date.year == year for op in operations)
    if not sold and not any(row.calculated for row in rows):
        return []
    months = [row.month for row in rows if not row.calculated and row.month <= end]
    return [DeclarationWarningOut(code="BEFORE_START", months=months)] if months else []


def _monthly(
    months: list[TaxMonth], payments: dict[date, DarfPaymentRecord], year: int
) -> list[DeclarationWarningOut]:
    """The monthly page's warnings for the year's months, one per kind."""
    by_warning: dict[TaxWarning, list[date]] = defaultdict(list)
    for month in months:
        if month.month.year == year:
            for warning in month_warnings(month, payments.get(month.month)):
                by_warning[warning].append(month.month)
    return [
        DeclarationWarningOut(code="MONTHLY", monthly_warning=warning, months=flagged)
        for warning, flagged in by_warning.items()
    ]


@router.put(
    "/cnpj/{ticker}",
    responses={
        404: {"model": ErrorOut, "description": "Ticker never traded"},
        422: {"model": ErrorOut, "description": "Invalid CNPJ"},
    },
)
def put_cnpj(ticker: str, payload: CnpjIn, session: SessionDep, user: UserDep) -> CnpjOut:
    """The user's own CNPJ for a ticker, over B3's (or where B3 has none)."""
    ticker = ticker.strip().upper()
    # A longer ticker can't have been traded (nor fit the column).
    if len(ticker) > MAX_TICKER or ticker not in repository.tax_classes(session, user.id):
        raise api_error(404, "TICKER_NOT_TRADED", ValueError(f"{ticker} was never traded"))
    try:
        cnpj = normalize_cnpj(payload.cnpj)
    except ValueError as e:
        raise api_error(422, "INVALID_CNPJ", e) from e
    repository.set_cnpj_override(session, user.id, ticker, cnpj)
    return CnpjOut(ticker=ticker, cnpj=cnpj)


@router.delete("/cnpj/{ticker}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cnpj(ticker: str, session: SessionDep, user: UserDep) -> None:
    """Drop the user's correction: B3's CNPJ, if any, is back."""
    ticker = ticker.strip().upper()
    if len(ticker) <= MAX_TICKER:  # a longer one has no correction to delete
        repository.delete_cnpj_override(session, user.id, ticker)
