"""Monthly income tax (IR) on swing-trade sales of B3 assets.

Pure: operations in, months out. Nothing calculated here is stored, so an
edit to an old trade fixes every later month on the next call.

Sources: Receita Federal, "Perguntas e Respostas IRPF" (chapter "Renda
variável") and IN RFB 1.585/2015. Each rule below carries its
source next to the code that applies it.

Rules, per calendar month:
- Two groups, each with its own losses: Comum (stocks, units, ETFs, BDRs) at 15%
  and FII at 20%. Fixed-income ETFs are left out (taxed at source by the
  fund, not by the investor).
- Stock gains are exempt when the month's stock sales total at most
  R$ 20,000; an exempt month's stock losses still accumulate. Units are
  not stocks here: no exemption, and their sales don't count for the limit.
- Result minus accumulated loss: positive is taxed, negative becomes the new
  accumulated loss. Losses never expire.
- The withheld tax (IRRF, 0.005% of sale value) is estimated, because the B3
  statement doesn't carry it: per day, and a day's IRRF of at most R$ 1,00
  is not withheld. It offsets the month's tax; the rest carries to later
  months of the same year only.
- A DARF under R$ 10,00 isn't paid: it is added to the next month, across
  the year boundary too.

No rounding happens here; values are rounded only for display.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from investtrack.core.calendar import darf_due_date
from investtrack.core.portfolio import (
    ZERO,
    AssetType,
    Operation,
    OpType,
    RealizedSale,
    StockEvent,
    realized_sales,
)

# IN RFB 1.585/2015: 15% on net gains in the stock market (Comum).
COMUM_RATE = Decimal("0.15")
# IN RFB 1.585/2015 / Perguntas e Respostas IRPF (FII quotas): 20%.
FII_RATE = Decimal("0.20")
# IN RFB 1.585/2015 / Perguntas e Respostas IRPF: stock gains are exempt
# when the month's stock sales are up to R$ 20,000.
STOCK_EXEMPTION_LIMIT = Decimal("20000")
# IN RFB 1.585/2015: IRRF of 0.005% on the sale value.
IRRF_RATE = Decimal("0.00005")
# IN RFB 1.585/2015: retention of at most R$ 1,00 is not withheld.
IRRF_MINIMUM = Decimal("1.00")
# Perguntas e Respostas IRPF: a DARF under R$ 10,00 is added to later months.
DARF_MINIMUM = Decimal("10")
DARF_CODE = "6015"


class TaxClass(StrEnum):
    STOCK = "STOCK"
    ETF = "ETF"
    BDR = "BDR"
    FII = "FII"
    FIXED_INCOME_ETF = "FIXED_INCOME_ETF"
    # A company's "11" ticker (TAEE11, SANB11): a certificate of deposit of
    # shares (CDA). The ticker guess makes every "11" an FII, so the user
    # corrects it per ticker, as with fixed-income ETFs.
    UNIT = "UNIT"


def tax_class(asset_type: AssetType) -> TaxClass:
    """Default tax class of an asset type: the same name.

    A fixed-income ETF looks like any ETF to the Carteira, so the user
    corrects it per ticker; that's why tax classes are a separate enum.
    """
    return TaxClass(asset_type.value)


class TaxGroup(StrEnum):
    COMUM = "COMUM"
    FII = "FII"


# Perguntas e Respostas IRPF: stocks, units, ETFs and BDRs share the common
# market's losses; FII losses only offset FII gains (IN RFB 1.585/2015).
# Fixed-income ETFs (Lei 13.043/2014) are taxed at source: no group.
_GROUP = {
    TaxClass.STOCK: TaxGroup.COMUM,
    TaxClass.UNIT: TaxGroup.COMUM,
    TaxClass.ETF: TaxGroup.COMUM,
    TaxClass.BDR: TaxGroup.COMUM,
    TaxClass.FII: TaxGroup.FII,
}


def tax_group(cls: TaxClass) -> TaxGroup | None:
    """The loss group of a tax class; None when it is taxed at source."""
    return _GROUP.get(cls)


@dataclass(frozen=True)
class OpeningBalance:
    start: date  # first day of a month
    comum_loss: Decimal = ZERO  # positive number = loss to offset
    fii_loss: Decimal = ZERO


@dataclass(frozen=True)
class GroupMonth:
    result: Decimal  # taxable result of the month (exempt stock gain excluded)
    loss_before: Decimal
    loss_used: Decimal
    loss_after: Decimal
    tax: Decimal


@dataclass(frozen=True)
class TaxMonth:
    month: date  # first day
    sales: list[RealizedSale]  # all sales of the month, fixed-income ETFs included
    excluded: list[str]  # tickers left out (FIXED_INCOME_ETF)
    stock_sales: Decimal  # value of STOCK sales, for the R$ 20,000 limit
    stock_exempt: bool
    comum: GroupMonth
    fii: GroupMonth
    irrf: Decimal  # this month's estimated IRRF
    irrf_used: Decimal
    irrf_carry: Decimal  # left for later months of the same year
    carried_in: Decimal  # DARF under R$ 10 from earlier months
    darf: Decimal  # 0 if under R$ 10
    carried_out: Decimal  # amount passed to the next month
    due_date: date
    same_day_trades: bool  # buy and sell of one ticker on one day
    sales_without_fees: bool


def _group_month(result: Decimal, loss_before: Decimal, rate: Decimal) -> GroupMonth:
    """Offset the accumulated loss, then tax what is left.

    IN RFB 1.585/2015 / Perguntas e Respostas IRPF: losses offset later gains of the same kind,
    with no time limit; the whole loss is used before anything is taxed.
    """
    net = result - loss_before
    if net > 0:
        return GroupMonth(result, loss_before, loss_before, ZERO, net * rate)
    used = min(result, loss_before) if result > 0 else ZERO
    return GroupMonth(result, loss_before, used, -net, ZERO)


def _irrf(sales: Iterable[RealizedSale]) -> Decimal:
    """Estimated IRRF of a month's taxed sales.

    IN RFB 1.585/2015: 0.005% of the sale value, and a retention of
    at most R$ 1,00 is not withheld. Brokers apply this per trading note,
    which the app doesn't have, so it is applied per day (an estimate).
    """
    per_day: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for sale in sales:
        per_day[sale.date] += sale.sale_value
    withheld = (value * IRRF_RATE for value in per_day.values())
    return sum((v for v in withheld if v > IRRF_MINIMUM), ZERO)


def _month_key(day: date) -> date:
    return day.replace(day=1)


def _next_month(month: date) -> date:
    return date(month.year + 1, 1, 1) if month.month == 12 else date(month.year, month.month + 1, 1)


def monthly_tax(
    operations: list[Operation],
    stock_events: Iterable[StockEvent],
    classes: Mapping[str, TaxClass],
    opening: OpeningBalance | None,
    until: date,
) -> list[TaxMonth]:
    """One TaxMonth per month from the start through `until`'s month.

    The start is `opening.start`, or the first sale's month when there is no
    opening. Months with no sales are listed too, since they carry the loss,
    IRRF and DARF balances. Sales before the opening start still shape the
    average price (they are in `operations`), but their results are already
    in the opening losses, so they are not counted again.

    `classes` must hold every sold ticker: guessing would tax an FII at 15%.
    """
    sales = realized_sales(operations, stock_events)
    if opening is not None:
        start = _month_key(opening.start)
    elif sales:
        start = _month_key(sales[0].date)
    else:
        return []

    for sale in sales:
        if sale.ticker not in classes:
            raise KeyError(f"no tax class for {sale.ticker}")

    by_month: dict[date, list[RealizedSale]] = defaultdict(list)
    for sale in sales:
        by_month[_month_key(sale.date)].append(sale)
    buys = {(op.ticker, op.date) for op in operations if op.op_type is OpType.BUY}

    comum_loss = opening.comum_loss if opening else ZERO
    fii_loss = opening.fii_loss if opening else ZERO
    irrf_carry = ZERO
    carried = ZERO
    months: list[TaxMonth] = []
    month = start
    while month <= _month_key(until):
        month_sales = by_month.get(month, [])
        taxed = [x for x in month_sales if classes[x.ticker] in _GROUP]
        excluded = sorted({x.ticker for x in month_sales if classes[x.ticker] not in _GROUP})

        stocks = [x for x in taxed if classes[x.ticker] is TaxClass.STOCK]
        stock_sales = sum((x.sale_value for x in stocks), ZERO)
        stock_result = sum((x.result for x in stocks), ZERO)
        # IN RFB 1.585/2015 / Perguntas e Respostas IRPF: the limit counts stock sales only (not
        # ETF, BDR or FII). Units are left out too: the exemption is for
        # "ações", and a unit is a certificate of deposit of shares. This is
        # the conservative reading (the Receita has no explicit answer for
        # units): if wrong, the user pays more, never less.
        # Perguntas e Respostas IRPF: an exempt month's stock losses can
        # still offset later gains, so only a gain is dropped.
        stock_exempt = stock_sales <= STOCK_EXEMPTION_LIMIT
        comum_result = sum(
            (x.result for x in taxed if _GROUP[classes[x.ticker]] is TaxGroup.COMUM), ZERO
        )
        if stock_exempt and stock_result > 0:
            comum_result -= stock_result
        fii_result = sum(
            (x.result for x in taxed if _GROUP[classes[x.ticker]] is TaxGroup.FII), ZERO
        )

        comum = _group_month(comum_result, comum_loss, COMUM_RATE)
        fii = _group_month(fii_result, fii_loss, FII_RATE)
        comum_loss, fii_loss = comum.loss_after, fii.loss_after

        # Perguntas e Respostas IRPF: IRRF not offset in the month can offset
        # later months of the same calendar year only.
        if month.month == 1:
            irrf_carry = ZERO
        irrf = _irrf(taxed)
        available = irrf + irrf_carry
        tax = comum.tax + fii.tax
        irrf_used = min(available, tax)
        irrf_carry = available - irrf_used

        # Perguntas e Respostas IRPF: a DARF under R$ 10,00 is added to the
        # next months' tax until the sum reaches R$ 10,00; the year doesn't matter.
        carried_in = carried
        due = tax - irrf_used + carried_in
        darf, carried = (ZERO, due) if due < DARF_MINIMUM else (due, ZERO)

        months.append(
            TaxMonth(
                month=month,
                sales=month_sales,
                excluded=excluded,
                stock_sales=stock_sales,
                stock_exempt=stock_exempt,
                comum=comum,
                fii=fii,
                irrf=irrf,
                irrf_used=irrf_used,
                irrf_carry=irrf_carry,
                carried_in=carried_in,
                darf=darf,
                carried_out=carried,
                due_date=darf_due_date(month),
                same_day_trades=any((x.ticker, x.date) in buys for x in month_sales),
                sales_without_fees=any(x.fees == 0 for x in month_sales),
            )
        )
        month = _next_month(month)
    return months
