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

Coupons (titles "com Juros Semestrais"), paid for the units held the day
before:
- Prefixado: 10% a year on R$ 1,000, i.e. 1000 x (1.10^0.5 - 1) per unit,
  on 1 January and 1 July;
- IPCA+: 6% a year on the VNA, i.e. VNA x (1.06^0.5 - 1) per unit, on the
  15th of the maturity's month and of the month six months off it. The VNA
  is R$ 1,000 on 15/07/2000 grown by each month's IPCA, a month's IPCA
  counting from the 15th of the next month; a month not published yet
  repeats the last one, and the coupon is flagged as an estimate.
Income tax is withheld on the whole coupon, by days since the purchase.
(The Tesouro deducts from the first coupon the interest already accrued
when the title was bought; the app doesn't, so that first coupon's tax is
a little higher here.)

For the return, a coupon is money taken out of the investment, like a sale.
A title still held at maturity is paid at its last price on or before the
maturity date (the file stops a few days before it).
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal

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

# Years of monthly payments after the first, for the titles that pay them.
_PAYMENT_YEARS = {TitleKind.EDUCA: 4, TitleKind.RENDA: 19}


@dataclass(frozen=True, order=True)
class Title:
    """A Tesouro title: its kind and maturity identify it (as on the Tesouro's site)."""

    kind: TitleKind
    maturity: date

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", TitleKind(self.kind))

    @property
    def label(self) -> str:
        """The name on the Tesouro's site. Educa+ and Renda+ are named by the
        year their monthly payments start; the file's maturity is the last one."""
        return f"{_NAMES[self.kind]} {self.maturity.year - _PAYMENT_YEARS.get(self.kind, 0)}"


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
        """Units held at the close of `day` (after that day's sales).

        Zero after the maturity: it was paid out on that day.
        """
        if day < self.start or day > self.title.maturity:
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


# --- coupons, maturity and series ---------------------------------------------

PREFIXADO_COUPON = Decimal(1000) * (Decimal("1.10").sqrt() - 1)
IPCA_COUPON_RATE = Decimal("1.06").sqrt() - 1
VNA_BASE = date(2000, 7, 15)
VNA_START = Decimal(1000)


@dataclass(frozen=True)
class Coupon:
    key: int
    day: date
    quantity: Decimal
    gross: Decimal
    ir: Decimal
    estimated: bool  # an IPCA coupon using an IPCA not published yet

    @property
    def net(self) -> Decimal:
        return self.gross - self.ir


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    return day.replace(year=day.year + month // 12, month=month % 12 + 1)


def coupon_dates(title: Title) -> list[date]:
    """Every coupon date until the maturity (inclusive), oldest first."""
    if title.kind is TitleKind.PREFIXADO_JS:
        last = title.maturity.replace(day=1)
    elif title.kind is TitleKind.IPCA_JS:
        last = title.maturity.replace(day=15)
    else:
        return []
    dates = []
    day = last
    while day >= VNA_BASE:
        dates.append(day)
        day = _add_months(day, -6)
    return sorted(dates)


def vna(day: date, ipca: Mapping[date, Decimal]) -> tuple[Decimal, bool]:
    """The IPCA+ title's updated face value on a 15th, and whether it is estimated."""
    value, estimated = VNA_START, False
    month = date(2000, 7, 1)
    last_month = _add_months(day.replace(day=1), -1)  # this month's IPCA counts next month
    known = sorted(ipca)
    while month <= last_month:
        if month in ipca:
            rate = ipca[month]
        else:
            estimated = True
            i = bisect_left(known, month)
            rate = ipca[known[i - 1]] if i else ZERO
        value *= 1 + rate / 100
        month = _add_months(month, 1)
    return value, estimated


def coupons(investments: Mapping[int, Treasury], prices: Prices, until: date) -> list[Coupon]:
    """Coupons paid until `until`, by day."""
    result = []
    for key, inv in investments.items():
        for day in coupon_dates(inv.title):
            # The last coupon is paid with the maturity: the last price has it.
            if not inv.start < day <= until or day >= inv.title.maturity:
                continue
            quantity = inv.held_on(day - timedelta(days=1))
            if quantity <= 0:
                continue
            if inv.title.kind is TitleKind.PREFIXADO_JS:
                per_unit, estimated = PREFIXADO_COUPON, False
            else:
                value, estimated = vna(day, prices.ipca)
                per_unit = value * IPCA_COUPON_RATE
            gross = quantity * per_unit
            ir = gross * ir_rate((day - inv.start).days)
            result.append(Coupon(key, day, quantity, gross, ir, estimated))
    return sorted(result, key=lambda c: (c.day, c.key))


def status(investment: Treasury, today: date) -> Literal["ACTIVE", "SOLD", "MATURED"]:
    """By the calendar: the file stops days before a maturity, so no price ever passes it."""
    if investment.sold_out_on is not None:
        return "SOLD"
    if today >= investment.title.maturity:
        return "MATURED"
    return "ACTIVE"


def maturity_value(investment: Treasury, day: date) -> Decimal | None:
    """What a Tesouro Prefixado pays at maturity: R$ 1,000 per unit held.

    None for the others: Selic and IPCA+ depend on rates not known yet, and
    the semiannual ones pay part of it as coupons.
    """
    if investment.title.kind is not TitleKind.PREFIXADO:
        return None
    return investment.held_on(day) * 1000


def _on_or_after(days: list[date], day: date) -> date | None:
    """The first day with data on or after `day`: holidays move to the next one."""
    i = bisect_left(days, day)
    return days[i] if i < len(days) else None


def _matures_on(inv: Treasury, days: list[date]) -> date | None:
    """The day of `days` the maturity is paid: the last one on or before it.

    Only once `days` go past the maturity; None if it is still to come (or
    nothing was held then).
    """
    if not days or days[-1] < inv.title.maturity or inv.sold_out_on is not None:
        return None
    i = bisect_right(days, inv.title.maturity)
    return days[i - 1] if i else None


def _unit_price(inv: Treasury, prices: Prices, day: date) -> Decimal:
    """Price per unit at the close of `day`: what was paid until a price after the purchase."""
    found = prices.price_day(inv.title, day)
    if found is None or found < inv.start:
        return inv.unit_price
    return prices.by_title[inv.title][found]


def _series(investments: Mapping[int, Treasury], prices: Prices, days: list[date]):
    """(key, day, held, unit price) for each day valued, and the flows by day."""
    held_days = []
    flows: dict[date, Decimal] = defaultdict(lambda: ZERO)
    paid = coupons(investments, prices, days[-1]) if days else []
    for key, inv in investments.items():
        if not prices.by_title.get(inv.title):
            continue  # no price at all yet: unknown, as for a CDB without CDI
        first = _on_or_after(days, inv.start)
        if first is None:
            continue
        flows[first] += inv.quantity * inv.unit_price
        for sale in inv.sales:
            day = _on_or_after(days, sale.day)
            if day is not None:
                flows[day] -= sale.quantity * sale.unit_price
        for c in paid:
            day = _on_or_after(days, c.day)
            if c.key == key and day is not None:
                flows[day] -= c.gross
        matured = _matures_on(inv, days)
        if matured is not None:
            flows[matured] -= inv.held_on(matured) * _unit_price(inv, prices, matured)
        for day in days[days.index(first) :]:
            if matured is not None and day >= matured:
                break
            held = inv.held_on(day)
            if held <= 0:
                break
            held_days.append((key, day, held, _unit_price(inv, prices, day)))
    return held_days, flows


def daily_series(
    investments: Mapping[int, Treasury], prices: Prices, days: list[date]
) -> tuple[dict[date, Decimal], dict[date, Decimal]]:
    """Gross values and flows of all purchases, ready to join the TWR.

    The same contract as fixed_income.daily_series: buying is money in on
    the first day, sales, coupons and the maturity are money out, and a
    value is what is left after that day's flows. An event on a day without
    data (a holiday) counts on the next day with data.
    """
    held_days, flows = _series(investments, prices, days)
    values: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for _, day, held, price in held_days:
        values[day] += held * price
    return dict(values), dict(flows)


def daily_net_values(
    investments: Mapping[int, Treasury], prices: Prices, days: list[date]
) -> dict[date, Decimal]:
    """Net values (after custody, IOF and income tax) on the days daily_series values."""
    held_days, _ = _series(investments, prices, days)
    if not held_days:
        return {}
    curves = _custody_per_unit(investments, prices, days[-1])
    values: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for key, day, held, price in held_days:
        inv = investments[key]
        custody = held * curves[key].get(day, ZERO)
        v = _taxed(inv.start, day, held, held * price, held * inv.unit_price, custody)
        values[day] += v.net
    return dict(values)


def money_in(investments: Mapping[int, Treasury], prices: Prices, today: date) -> Decimal | None:
    """Money put into Tesouro minus what came out (sales, coupons, maturity) until `today`.

    None while a maturity's payout is unknown.
    """
    total = ZERO
    for inv in investments.values():
        if inv.start > today:
            continue
        total += inv.quantity * inv.unit_price
        total -= sum((s.quantity * s.unit_price for s in inv.sales if s.day <= today), ZERO)
        if inv.title.maturity <= today:
            held = inv.held_on(inv.title.maturity)
            if held > 0:
                price = prices.price_on(inv.title, inv.title.maturity)
                if price is None:
                    return None
                total -= held * price
    total -= sum((c.gross for c in coupons(investments, prices, today)), ZERO)
    return total


# --- price changes -------------------------------------------------------------


def price_changes(points: Sequence[tuple[date, Decimal]]) -> dict[str, Decimal | None]:
    """How much the buy-back price moved, in %: since the day before, in 30 days
    and in 12 months, each against the last price on or before that day.

    `points` are (day, price), oldest first. None where the history is too short.
    """
    if not points:
        return {"day": None, "month": None, "year": None}
    days = [d for d, _ in points]
    last_day, last = points[-1]

    def since(ref: date) -> Decimal | None:
        i = bisect_right(days, ref)
        if i == 0:
            return None
        before = points[i - 1][1]
        return (last / before - 1) * 100

    return {
        "day": (last / points[-2][1] - 1) * 100 if len(points) > 1 else None,
        "month": since(last_day - timedelta(days=30)),
        "year": since(last_day - timedelta(days=365)),
    }
