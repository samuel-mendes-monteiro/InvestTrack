"""Pure Tesouro Direto calculations.

Like fixed_income.py, this module has no database, HTTP or I/O.

Unlike a CDB, a Tesouro title has a market price: the Tesouro buys it back
every business day at a price it publishes (PU Venda), which moves with
interest rates. So the value is not a formula on the rate paid:

    value = quantity held x last published buy-back price

Each purchase is valued on its own, as the Tesouro itself does: its own
start date, hence its own income tax bracket. A day without a price
(weekend, holiday, today before the file is updated) uses the last one.

Custody: B3 charges 0.20% a year on the value, accrued each calendar day.
The Tesouro Selic is exempt on the investor's first R$ 10,000 in Tesouro
Selic, so only the share above it pays; that share is the same for all of
the investor's Selic purchases. B3 collects it in January and July, but the
app tracks no cash: the custody accrued since the purchase is deducted from
the net value, and from the gain before income tax, as the Tesouro does.

All units of a purchase are bought on the same day, so every unit accrues
the same custody: it is kept per unit, and a sale takes the custody of the
units it sells.

Taxes on a sale (or on the value, if sold that day), as for a CDB:
- IOF on the gain, if sold within 30 days (Decreto 6.306/2007);
- income tax on the gain minus IOF, by calendar days held (Lei 11.033/2004).
"""

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from investtrack.core.fixed_income import iof_rate, ir_rate
from investtrack.core.portfolio import ONE, ZERO

CUSTODY_RATE = Decimal("0.002")  # a year, on the value
SELIC_CUSTODY_EXEMPT = Decimal("10000")
HUNDREDTH = Decimal("0.01")  # the Tesouro sells titles in hundredths


class TitleKind(StrEnum):
    SELIC = "SELIC"  # LFT
    PREFIXADO = "PREFIXADO"  # LTN
    PREFIXADO_JS = "PREFIXADO_JS"  # NTN-F: semiannual coupons
    IPCA = "IPCA"  # NTN-B Principal
    IPCA_JS = "IPCA_JS"  # NTN-B: semiannual coupons
    RENDA = "RENDA"  # Renda+ Aposentadoria Extra
    EDUCA = "EDUCA"  # Educa+


_NAMES = {
    TitleKind.SELIC: "Tesouro Selic",
    TitleKind.PREFIXADO: "Tesouro Prefixado",
    TitleKind.PREFIXADO_JS: "Tesouro Prefixado com Juros Semestrais",
    TitleKind.IPCA: "Tesouro IPCA+",
    TitleKind.IPCA_JS: "Tesouro IPCA+ com Juros Semestrais",
    TitleKind.RENDA: "Tesouro Renda+",
    TitleKind.EDUCA: "Tesouro Educa+",
}


@dataclass(frozen=True, order=True)
class Title:
    """A Tesouro title: its kind and maturity identify it (as on the Tesouro's site)."""

    kind: TitleKind
    maturity: date

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", TitleKind(self.kind))

    @property
    def label(self) -> str:
        return f"{_NAMES[self.kind]} {self.maturity.year}"


def _decimal(value, field: str) -> None:
    if not isinstance(value, Decimal):
        raise TypeError(f"{field} must be a Decimal, never a float")


@dataclass(frozen=True)
class Sale:
    """Units sold back to the Tesouro before maturity."""

    day: date
    quantity: Decimal
    unit_price: Decimal  # what the Tesouro paid per unit, before taxes

    def __post_init__(self) -> None:
        _decimal(self.quantity, "quantity")
        _decimal(self.unit_price, "unit_price")
        if self.quantity <= 0:
            raise ValueError("quantity sold must be greater than zero")
        if self.quantity % HUNDREDTH:
            raise ValueError("quantity must be in hundredths of a title")
        if self.unit_price <= 0:
            raise ValueError("unit price must be greater than zero")


class SaleTooLargeError(ValueError):
    """Selling more units than are still held that day."""

    def __init__(self, day: date, requested: Decimal, available: Decimal):
        self.day = day
        self.requested = requested
        self.available = available
        super().__init__(f"cannot sell {requested} on {day}: only {available} held then")


@dataclass(frozen=True)
class Treasury:
    """One purchase of a Tesouro title, and its sales."""

    title: Title
    start: date
    quantity: Decimal
    unit_price: Decimal  # paid per unit
    sales: tuple[Sale, ...] = ()

    def __post_init__(self) -> None:
        _decimal(self.quantity, "quantity")
        _decimal(self.unit_price, "unit_price")
        if self.quantity <= 0:
            raise ValueError("quantity must be greater than zero")
        if self.quantity % HUNDREDTH:
            raise ValueError("quantity must be in hundredths of a title")
        if self.unit_price <= 0:
            raise ValueError("unit price must be greater than zero")
        if self.start >= self.title.maturity:
            raise ValueError("the purchase must be before the maturity")
        sales = tuple(sorted(self.sales, key=lambda s: s.day))
        held = self.quantity
        for sale in sales:
            # After the purchase day (no gain yet on it), until the maturity.
            if not self.start < sale.day <= self.title.maturity:
                raise ValueError("a sale must be after the purchase and until the maturity")
            if sale.quantity > held:
                raise SaleTooLargeError(sale.day, sale.quantity, held)
            held -= sale.quantity
        object.__setattr__(self, "sales", sales)

    def held_on(self, day: date) -> Decimal:
        """Units held at the close of `day` (after that day's sales)."""
        if day < self.start:
            return ZERO
        return self.quantity - sum((s.quantity for s in self.sales if s.day <= day), ZERO)

    @property
    def sold_out_on(self) -> date | None:
        held = self.quantity
        for sale in self.sales:
            held -= sale.quantity
            if held == 0:
                return sale.day
        return None

    @property
    def end(self) -> date:
        """Last day anything is held: the last sale or the maturity."""
        return self.sold_out_on or self.title.maturity


class Prices:
    """Buy-back price (PU Venda) of each title by day, and the IPCA by month."""

    def __init__(
        self,
        by_title: Mapping[Title, Mapping[date, Decimal]],
        ipca: Mapping[date, Decimal] | None = None,
    ):
        self.by_title = {t: dict(v) for t, v in by_title.items()}
        self.ipca = dict(ipca or {})
        self._days = {t: sorted(v) for t, v in self.by_title.items()}

    def price_day(self, title: Title, day: date) -> date | None:
        """The last day on or before `day` with a price for the title."""
        days = self._days.get(title, [])
        i = bisect_right(days, day)
        return days[i - 1] if i else None

    def price_on(self, title: Title, day: date) -> Decimal | None:
        found = self.price_day(title, day)
        return None if found is None else self.by_title[title][found]

    @property
    def last_day(self) -> date | None:
        """Newest day with any price: how far the published file goes."""
        return max((days[-1] for days in self._days.values() if days), default=None)


@dataclass(frozen=True)
class TreasuryValuation:
    day: date  # the day of the price used
    quantity: Decimal
    gross: Decimal
    principal: Decimal  # what was paid for the units valued
    custody: Decimal  # accrued on those units since the purchase
    iof: Decimal
    ir: Decimal

    @property
    def net(self) -> Decimal:
        return self.gross - self.custody - self.iof - self.ir

    @property
    def gross_return(self) -> Decimal:
        """Gross return since the purchase, %."""
        return (self.gross / self.principal - 1) * 100


def _taxed(start: date, day: date, quantity, gross, principal, custody) -> TreasuryValuation:
    gain = max(gross - principal - custody, ZERO)
    held = (day - start).days
    iof = gain * iof_rate(held)
    ir = (gain - iof) * ir_rate(held)
    return TreasuryValuation(day, quantity, gross, principal, custody, iof, ir)


def _days(first: date, last: date):
    day = first
    while day < last:
        yield day
        day += timedelta(days=1)


def _custody_per_unit(
    investments: Mapping[int, Treasury], prices: Prices, until: date
) -> dict[int, dict[date, Decimal]]:
    """Custody each unit accrued from its purchase until the start of each day.

    curve[key][d] = sum over the calendar days from the start to d (not
    included) of price x 0.20% / 365 x the taxable share of that day. A day
    before the first price uses the price paid.
    """
    if not investments:
        return {}
    first = min(i.start for i in investments.values())
    curves: dict[int, dict[date, Decimal]] = {k: {} for k in investments}
    running = {k: ZERO for k in investments}
    selic = {k: i for k, i in investments.items() if i.title.kind is TitleKind.SELIC}
    daily = CUSTODY_RATE / 365
    for day in _days(first, until + timedelta(days=1)):
        price = {
            k: prices.price_on(i.title, day) or i.unit_price
            for k, i in investments.items()
            if i.start <= day
        }
        selic_total = sum((selic[k].held_on(day) * price[k] for k in selic if k in price), ZERO)
        selic_share = (
            max(selic_total - SELIC_CUSTODY_EXEMPT, ZERO) / selic_total if selic_total else ZERO
        )
        for key, inv in investments.items():
            if day < inv.start:
                continue
            curves[key][day] = running[key]
            share = selic_share if inv.title.kind is TitleKind.SELIC else ONE
            running[key] += price[key] * daily * share
    return curves


def valuations(
    investments: Mapping[int, Treasury], prices: Prices, day: date
) -> dict[int, TreasuryValuation | None]:
    """Each purchase's value on `day` (or its last price before), with taxes.

    All at once: the Selic custody exemption depends on all of them. A
    purchase made after the last published price is worth what was paid.
    None when the title has no price at all yet (still downloading).
    """
    curves = _custody_per_unit(investments, prices, day)
    last_day = prices.last_day
    result: dict[int, TreasuryValuation | None] = {}
    for key, inv in investments.items():
        on = min(day, inv.title.maturity)
        held = inv.held_on(on)
        principal = held * inv.unit_price
        if last_day is not None and inv.start > last_day:
            result[key] = TreasuryValuation(inv.start, held, principal, principal, ZERO, ZERO, ZERO)
            continue
        price_day = prices.price_day(inv.title, on)
        if price_day is None or day < inv.start:
            result[key] = None
            continue
        price_day = max(price_day, inv.start)
        gross = held * prices.price_on(inv.title, on)
        custody = held * curves[key].get(price_day, ZERO)
        result[key] = _taxed(inv.start, price_day, held, gross, principal, custody)
    return result


def sale_valuations(
    investments: Mapping[int, Treasury], prices: Prices
) -> dict[int, list[TreasuryValuation]]:
    """Taxes on each sale, in the order of investment.sales."""
    last = max((s.day for i in investments.values() for s in i.sales), default=None)
    if last is None:
        return {k: [] for k in investments}
    curves = _custody_per_unit(investments, prices, last)
    return {
        key: [
            _taxed(
                inv.start,
                s.day,
                s.quantity,
                s.quantity * s.unit_price,
                s.quantity * inv.unit_price,
                s.quantity * curves[key][s.day],
            )
            for s in inv.sales
        ]
        for key, inv in investments.items()
    }
