"""Annual income tax declaration (IRPF): what the investor reports for a year.

Pure: operations in, declaration lines out. Nothing calculated here is
stored, so an edit to an old trade fixes the report on the next call.

Sources: Receita Federal, "Programa IRPF 2026" and "Perguntas e Respostas
IRPF 2026". The codes below come from the 2026 program (CODES_YEAR) and
must be rechecked when Receita publishes the 2027 program.

Bens e Direitos: each asset held on 31/12 of the previous year or of this
one is a line, valued at its cost (quantity x average price, fees included),
the same average price the Carteira shows. The market value is not reported.

No rounding happens here; values are rounded only for display.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from investtrack.core.fixed_income import (
    FixedIncome,
    Product,
    Valuation,
    is_estimated,
    partial_valuations,
    taxes,
    value_on,
)
from investtrack.core.income import Income, IncomeType
from investtrack.core.portfolio import (
    ZERO,
    AppliedStockEvent,
    Operation,
    Position,
    StockEvent,
    StockEventType,
    calculate_position,
)
from investtrack.core.tax import TaxClass, TaxGroup, TaxMonth, tax_group
from investtrack.core.treasury import (
    Prices,
    Treasury,
    coupons,
    sale_valuations,
    valuations,
)

CODES_YEAR = 2026

# (grupo, código) in Bens e Direitos. They come from the IRPF 2026 program
# and are still to be confirmed in the 2027 program (not published yet):
# they are not verified against it.
ASSET_CODES: dict[TaxClass, tuple[str, str]] = {
    TaxClass.STOCK: ("03", "01"),  # ações
    TaxClass.UNIT: ("03", "01"),  # units are certificates of shares: same code
    TaxClass.FII: ("07", "03"),  # fundos imobiliários
    TaxClass.ETF: ("07", "09"),  # fundos de índice (ETF)
    TaxClass.FIXED_INCOME_ETF: ("07", "08"),  # ETF de renda fixa
    TaxClass.BDR: ("04", "04"),  # BDR
}


@dataclass(frozen=True)
class AssetItem:
    ticker: str
    tax_class: TaxClass
    group: str
    code: str
    quantity_before: Decimal  # on 31/12 of the previous year
    cost_before: Decimal
    quantity: Decimal  # on `end`
    avg_price: Decimal
    cost: Decimal


def asset_items(
    operations: list[Operation],
    stock_events: Iterable[StockEvent],
    classes: Mapping[str, TaxClass],
    year: int,
    end: date,
) -> list[AssetItem]:
    """Bens e Direitos lines: positions on 31/12 of year-1 and on `end`.

    `end` is 31/12 of `year`, or today for the current year. Operations
    dated up to the day count, and so do events whose record date is up to
    it (an event applies at the end of its record date).
    """
    before_day = date(year - 1, 12, 31)
    events = list(stock_events)
    by_ticker: dict[str, list[Operation]] = {}
    for op in operations:
        by_ticker.setdefault(op.ticker, []).append(op)

    items: list[AssetItem] = []
    for ticker, ops in by_ticker.items():
        before = _position_on(ops, events, before_day)
        now = _position_on(ops, events, end)
        if before.quantity == ZERO and now.quantity == ZERO:
            continue
        if ticker not in classes:
            raise ValueError(f"{ticker} has no tax class")
        tax_class = classes[ticker]
        group, code = ASSET_CODES[tax_class]
        items.append(
            AssetItem(
                ticker=ticker,
                tax_class=tax_class,
                group=group,
                code=code,
                quantity_before=before.quantity,
                cost_before=before.quantity * before.avg_price,
                quantity=now.quantity,
                avg_price=now.avg_price,
                cost=now.quantity * now.avg_price,
            )
        )
    return sorted(items, key=lambda i: (i.group, i.code, i.ticker))


def _position_on(ops: list[Operation], events: list[StockEvent], day: date) -> Position:
    until = [op for op in ops if op.date <= day]
    if not until:  # not bought yet: calculate_position needs at least one operation
        return Position(ops[0].ticker, ZERO, ZERO, ZERO)
    return calculate_position(until, [e for e in events if e.record_date <= day])


# (grupo, código) in Bens e Direitos for fixed income. From the IRPF 2026
# program; still to be confirmed in the 2027 program.
FIXED_INCOME_CODES: dict[Product, tuple[str, str]] = {
    Product.CDB: ("04", "02"),  # CDB
    Product.LCI: ("04", "03"),  # LCI
    Product.LCA: ("04", "03"),  # LCA
    Product.TESOURO: ("04", "02"),  # títulos públicos (Tesouro Direto), like a CDB
}


class Line(StrEnum):
    """Lines of the income sheets (IRPF 2026 program; to be confirmed in 2027)."""

    DIVIDENDS = "09"  # Isentos: lucros e dividendos
    FII_INCOME = "26"  # Isentos: rendimentos de FII/FIAGRO
    LCI_LCA = "12"  # Isentos: LCI, LCA, CRI, CRA
    BONUS = "18"  # Isentos: incorporação de reservas (bonificação)
    EXEMPT_STOCK_GAINS = "20"  # Isentos: ganhos até R$ 20.000 em vendas no mês
    JCP = "10"  # Tributação exclusiva: juros sobre capital próprio
    FIXED_INCOME = "06"  # Tributação exclusiva: aplicações financeiras


ISENTOS = {Line.DIVIDENDS, Line.FII_INCOME, Line.LCI_LCA, Line.BONUS, Line.EXEMPT_STOCK_GAINS}
EXCLUSIVA = {Line.JCP, Line.FIXED_INCOME}

# Dividends and bonus shares of companies (not BDR, ETF or FII) have the
# Isentos lines; units are certificates of shares, so they follow stocks.
_SHARE_CLASSES = (TaxClass.STOCK, TaxClass.UNIT)

# Lei 15.270/2025: dividends above this from one payer in a month are taxed
# at source ("superior a R$ 50.000,00"). Only a warning here.
LARGE_DIVIDEND_LIMIT = Decimal("50000")


@dataclass(frozen=True)
class FixedIncomeItem:
    key: int
    name: str
    product: Product
    group: str
    code: str
    value_before: Decimal  # gross, on 31/12 of the previous year
    value: Decimal  # gross, on `end`
    estimated: bool


def _gross_held_on(
    investment: FixedIncome,
    day: date,
    business_days: list[date],
    cdi: dict[date, Decimal],
    ipca: dict[date, Decimal],
) -> Decimal:
    """Gross value on `day` while the money is invested, else zero.

    The day of redemption or maturity is already out: the money was paid.
    """
    if not investment.start <= day < investment.end:
        return ZERO
    valuation = value_on(investment, day, business_days, cdi, ipca)
    return valuation.gross if valuation else ZERO


def fixed_income_items(
    investments: Mapping[int, FixedIncome],
    year: int,
    end: date,
    business_days: list[date],
    cdi: dict[date, Decimal],
    ipca: dict[date, Decimal],
) -> list[FixedIncomeItem]:
    """Bens e Direitos lines for fixed income, valued by formula (gross)."""
    before_day = date(year - 1, 12, 31)
    items: list[FixedIncomeItem] = []
    for key, inv in investments.items():
        before = _gross_held_on(inv, before_day, business_days, cdi, ipca)
        now = _gross_held_on(inv, end, business_days, cdi, ipca)
        if before == ZERO and now == ZERO:
            continue
        group, code = FIXED_INCOME_CODES[inv.product]
        # An estimate matters only for a value that is reported: a zero value
        # (not yet bought, or redeemed) has nothing to estimate.
        estimated = (now != ZERO and is_estimated(inv, end, ipca)) or (
            before != ZERO and is_estimated(inv, before_day, ipca)
        )
        items.append(
            FixedIncomeItem(
                key=key,
                name=inv.name,
                product=inv.product,
                group=group,
                code=code,
                value_before=before,
                value=now,
                estimated=estimated,
            )
        )
    return sorted(items, key=lambda i: (i.group, i.code, i.name, i.key))


@dataclass(frozen=True)
class Redemption:
    key: int
    product: Product
    day: date
    gross: Decimal
    principal: Decimal  # the money invested in what was redeemed
    iof: Decimal
    ir: Decimal
    custody: Decimal = ZERO  # Tesouro: B3's custody on what was redeemed

    @property
    def gain(self) -> Decimal:
        return self.gross - self.principal

    @property
    def net_gain(self) -> Decimal:
        return self.gain - self.custody - self.iof - self.ir


def _redemption(key: int, inv: FixedIncome, v: Valuation) -> Redemption:
    return Redemption(key, inv.product, v.day, v.gross, v.principal, v.iof, v.ir)


def redemptions(
    investments: Mapping[int, FixedIncome],
    year: int,
    end: date,
    business_days: list[date],
    cdi: dict[date, Decimal],
    ipca: dict[date, Decimal],
) -> list[Redemption]:
    """Partial withdrawals and final redemptions made in `year`, up to `end`.

    Income on fixed income counts when it is redeemed, not while it accrues.
    """

    def counts(day: date) -> bool:
        return day.year == year and day <= end

    result: list[Redemption] = []
    for key, inv in investments.items():
        for p in partial_valuations(inv, business_days, cdi, ipca):
            if p is not None and counts(p.day):
                result.append(_redemption(key, inv, p))
        if counts(inv.end):
            left = value_on(inv, inv.end, business_days, cdi, ipca)
            if left is not None:
                # What was left after the withdrawals, taxed as of the end day
                # itself (which may not be a business day).
                share = left.principal / inv.amount
                result.append(_redemption(key, inv, taxes(inv, inv.end, left.gross, share)))
    return sorted(result, key=lambda r: (r.day, r.key))


# --- Tesouro Direto: keys are -id, so they never meet a fixed income's id. ---


def treasury_items(
    investments: Mapping[int, Treasury], year: int, end: date, prices: Prices
) -> list[FixedIncomeItem]:
    """Bens e Direitos lines for Tesouro, at cost (units held x price paid).

    The Receita asks titles at their acquisition cost, as the broker's
    report shows them; the market value is not reported.
    """
    before_day = date(year - 1, 12, 31)
    items = []
    for key, inv in investments.items():
        before = inv.held_on(before_day) * inv.unit_price
        now = inv.held_on(min(end, inv.title.maturity - timedelta(days=1))) * inv.unit_price
        if end >= inv.title.maturity:
            now = ZERO
        if before == ZERO and now == ZERO:
            continue
        group, code = FIXED_INCOME_CODES[Product.TESOURO]
        items.append(
            FixedIncomeItem(
                key=-key,
                name=inv.title.label,
                product=Product.TESOURO,
                group=group,
                code=code,
                value_before=before,
                value=now,
                estimated=False,
            )
        )
    return sorted(items, key=lambda i: (i.group, i.code, i.name, i.key))


def treasury_redemptions(
    investments: Mapping[int, Treasury], year: int, end: date, prices: Prices
) -> list[Redemption]:
    """Sales, coupons and maturities of Tesouro in `year`, up to `end`."""

    def counts(day: date) -> bool:
        return day.year == year and day <= end

    result: list[Redemption] = []
    for key, sold in sale_valuations(investments, prices).items():
        inv = investments[key]
        for sale, v in zip(inv.sales, sold, strict=True):
            if counts(sale.day):
                result.append(
                    Redemption(
                        -key,
                        Product.TESOURO,
                        sale.day,
                        v.gross,
                        v.principal,
                        v.iof,
                        v.ir,
                        v.custody,
                    )
                )
    for c in coupons(investments, prices, end):
        if counts(c.day):
            result.append(Redemption(-c.key, Product.TESOURO, c.day, c.gross, ZERO, ZERO, c.ir))
    for maturity in {i.title.maturity for i in investments.values() if counts(i.title.maturity)}:
        values = valuations(investments, prices, maturity)
        for key, inv in investments.items():
            v = values[key]
            if inv.title.maturity != maturity or v is None or v.quantity <= 0:
                continue
            result.append(
                Redemption(
                    -key, Product.TESOURO, maturity, v.gross, v.principal, v.iof, v.ir, v.custody
                )
            )
    return sorted(result, key=lambda r: (r.day, r.key))


@dataclass(frozen=True)
class IncomeLine:
    line: Line
    payer: str  # CNPJ when known, else the ticker (fixed income: "fixed:<key>")
    tickers: tuple[str, ...]
    amount: Decimal
    # The fixed-income investments whose redemptions make up the line: with
    # them the page can ask the bank's CNPJ even for one opened and redeemed
    # within the year, which has no Bens e Direitos item.
    fixed_income: tuple[int, ...] = ()


def income_lines(
    incomes: list[Income],
    classes: Mapping[str, TaxClass],
    payer_of: Mapping[str, str],
    bonuses: list[AppliedStockEvent],
    redemptions: list[Redemption],
    bank_of: Mapping[int, str],
    exempt_stock_gains: Decimal,
    year: int,
) -> tuple[list[IncomeLine], list[str]]:
    """Income lines grouped by payer, and tickers whose income has no line.

    Income counts on the payment date (what reached the account), not the
    record date. The tickers returned (BDR, ETF, ...) must be reviewed by hand.
    """
    amounts: dict[tuple[Line, str], Decimal] = defaultdict(lambda: ZERO)
    tickers: dict[tuple[Line, str], set[str]] = defaultdict(set)
    keys: dict[tuple[Line, str], set[int]] = defaultdict(set)
    review: set[str] = set()

    def add(line: Line, payer: str, amount: Decimal, ticker: str | None = None) -> None:
        amounts[(line, payer)] += amount
        if ticker:
            tickers[(line, payer)].add(ticker)

    for inc in incomes:
        if inc.date.year != year:
            continue
        if inc.ticker not in classes:
            raise ValueError(f"{inc.ticker} has no tax class")
        tax_class = classes[inc.ticker]
        payer = payer_of.get(inc.ticker, inc.ticker)
        shares = tax_class in _SHARE_CLASSES
        if shares and inc.income_type is IncomeType.DIVIDEND:
            add(Line.DIVIDENDS, payer, inc.amount, inc.ticker)
        elif shares and inc.income_type is IncomeType.JCP:
            add(Line.JCP, payer, inc.net, inc.ticker)  # taxed at source: net
        elif tax_class is TaxClass.FII and inc.income_type is IncomeType.DISTRIBUTION:
            add(Line.FII_INCOME, payer, inc.amount, inc.ticker)
        else:  # BDR, ETF, fixed-income ETF, or a combination with no line
            review.add(inc.ticker)

    for applied in bonuses:
        event = applied.event
        if not (
            event.event_type is StockEventType.BONUS
            and event.record_date.year == year
            and event.unit_cost > 0
        ):
            continue
        if event.ticker not in classes:
            raise ValueError(f"{event.ticker} has no tax class")
        if classes[event.ticker] not in _SHARE_CLASSES:
            review.add(event.ticker)  # a bonus outside shares has no line
            continue
        new_shares = applied.quantity_after - applied.quantity_before
        payer = payer_of.get(event.ticker, event.ticker)
        add(Line.BONUS, payer, new_shares * event.unit_cost, event.ticker)

    for red in redemptions:
        if red.day.year != year:
            continue
        payer = bank_of.get(red.key, f"fixed:{red.key}")
        line = Line.LCI_LCA if red.product in (Product.LCI, Product.LCA) else Line.FIXED_INCOME
        add(line, payer, red.net_gain)
        keys[(line, payer)].add(red.key)

    if exempt_stock_gains > 0:
        add(Line.EXEMPT_STOCK_GAINS, "", exempt_stock_gains)

    lines = [
        IncomeLine(
            line,
            payer,
            tuple(sorted(tickers[(line, payer)])),
            amount,
            tuple(sorted(keys[(line, payer)])),
        )
        for (line, payer), amount in amounts.items()
    ]
    return sorted(lines, key=lambda x: (x.line, x.payer)), sorted(review)


def large_dividend_payers(
    incomes: list[Income],
    classes: Mapping[str, TaxClass],
    payer_of: Mapping[str, str],
    year: int,
) -> list[tuple[str, date]]:
    """(payer, first day of month) where one payer paid more than R$ 50.000.

    Only stocks and units count, the same incomes that reach line 09.
    """
    totals: dict[tuple[str, date], Decimal] = defaultdict(lambda: ZERO)
    for inc in incomes:
        if (
            inc.income_type is IncomeType.DIVIDEND
            and inc.date.year == year
            and classes.get(inc.ticker) in _SHARE_CLASSES
        ):
            payer = payer_of.get(inc.ticker, inc.ticker)
            totals[(payer, inc.date.replace(day=1))] += inc.amount
    return sorted(k for k, v in totals.items() if v > LARGE_DIVIDEND_LIMIT)


@dataclass(frozen=True)
class VariableIncomeMonth:
    month: date
    calculated: bool  # False before the start of the calculation
    comum_result: Decimal
    fii_result: Decimal
    comum_irrf: Decimal
    fii_irrf: Decimal
    comum_paid: Decimal | None  # None: no DARF payment recorded for the month
    fii_paid: Decimal | None
    comum_loss_before: Decimal
    fii_loss_before: Decimal


def variable_income(
    months: list[TaxMonth],
    classes: Mapping[str, TaxClass],
    paid: Mapping[date, Decimal],
    year: int,
) -> list[VariableIncomeMonth]:
    """The 12 Renda Variável rows of `year`, Comum and FII apart.

    The program asks each group on its own screen with its own IRRF and tax
    paid, while the app has one of each per month. The split is this app's
    choice and always adds up to the month: Comum is computed, FII is the
    rest. IRRF follows each group's share of the taxed sale value; what was
    paid follows each group's share of the month's tax (all to Comum when
    there is no tax).
    """
    by_month = {m.month: m for m in months if m.month.year == year}
    rows: list[VariableIncomeMonth] = []
    for number in range(1, 13):
        first = date(year, number, 1)
        tm = by_month.get(first)
        if tm is None:
            rows.append(
                VariableIncomeMonth(first, False, ZERO, ZERO, ZERO, ZERO, None, None, ZERO, ZERO)
            )
            continue
        comum_irrf = _comum_irrf_share(tm, classes)
        total_paid = paid.get(first)
        if total_paid is None:
            comum_paid = fii_paid = None
        else:
            tax = tm.comum.tax + tm.fii.tax
            comum_paid = total_paid * tm.comum.tax / tax if tax > 0 else total_paid
            fii_paid = total_paid - comum_paid
        rows.append(
            VariableIncomeMonth(
                month=first,
                calculated=True,
                comum_result=tm.comum.result,
                fii_result=tm.fii.result,
                comum_irrf=comum_irrf,
                fii_irrf=tm.irrf - comum_irrf,
                comum_paid=comum_paid,
                fii_paid=fii_paid,
                comum_loss_before=tm.comum.loss_before,
                fii_loss_before=tm.fii.loss_before,
            )
        )
    return rows


def _comum_irrf_share(tm: TaxMonth, classes: Mapping[str, TaxClass]) -> Decimal:
    """Comum's part of the month's IRRF, by sale value.

    Only sales with a group count, as in `monthly_tax`: fixed-income ETFs are
    taxed at source and have no IRRF here.
    """
    taxed = ZERO
    comum = ZERO
    for sale in tm.sales:
        group = tax_group(classes[sale.ticker])
        if group is None:
            continue
        taxed += sale.sale_value
        if group is TaxGroup.COMUM:
            comum += sale.sale_value
    return tm.irrf * comum / taxed if taxed > 0 else ZERO


def exempt_stock_gains(
    months: list[TaxMonth], classes: Mapping[str, TaxClass], year: int
) -> Decimal:
    """Line 20: stock gains of months whose stock sales stayed up to R$ 20.000.

    IN RFB 1.585/2015 art. 59 and Perguntas e Respostas IRPF. It is the same
    STOCK result `monthly_tax` takes out of the taxable result (units are not
    stocks there); a month with a loss has nothing to report.
    """
    total = ZERO
    for tm in months:
        if tm.month.year != year or not tm.stock_exempt:
            continue
        result = sum((x.result for x in tm.sales if classes[x.ticker] is TaxClass.STOCK), ZERO)
        if result > 0:
            total += result
    return total


def possibly_missing_income(
    first_held: Mapping[str, date], first_synced: Mapping[str, date]
) -> list[str]:
    """Tickers held for over a year before income was first synced.

    The income source only covers about the last year, so older payments may
    be missing from the report. A ticker never synced is not flagged.
    """
    return sorted(
        ticker
        for ticker, held in first_held.items()
        if ticker in first_synced and first_synced[ticker] - timedelta(days=365) > held
    )
