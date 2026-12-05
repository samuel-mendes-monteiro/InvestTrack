"""Monthly income tax: the pure calculation plus what only the API knows
(today's date, the DARFs the user marked as paid)."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from fastapi import APIRouter, Path, status

from investtrack.api.deps import EventsDep, SessionDep, TodayDep, UserDep
from investtrack.api.errors import api_error
from investtrack.api.schemas import (
    DarfPaymentIn,
    ErrorOut,
    TaxClassIn,
    TaxClassOut,
    TaxGroupOut,
    TaxMonthDetailOut,
    TaxMonthOut,
    TaxSaleOut,
    TaxSettingsIO,
    TaxSettingsOut,
    TaxStatus,
    TaxWarning,
    TaxYearOut,
)
from investtrack.core.tax import ZERO, GroupMonth, OpeningBalance, TaxMonth, tax_group
from investtrack.storage import repository
from investtrack.storage.models import DarfPaymentRecord

router = APIRouter(prefix="/tax", tags=["tax"])

Year = Annotated[int, Path(ge=1900, le=9999)]
MonthNumber = Annotated[int, Path(ge=1, le=12)]


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _status(month: TaxMonth, paid: DarfPaymentRecord | None, today: date) -> TaxStatus:
    if paid is not None:
        return "PAID"
    if month.darf == 0:
        return "CARRIED" if month.carried_out > 0 else "NO_TAX"
    return "OVERDUE" if today > month.due_date else "DUE"


def month_warnings(month: TaxMonth, paid: DarfPaymentRecord | None) -> list[TaxWarning]:
    warnings: list[TaxWarning] = []
    if month.same_day_trades:
        warnings.append("SAME_DAY_TRADES")
    if month.sales_without_fees:
        warnings.append("SALES_WITHOUT_FEES")
    if paid is not None and paid.amount != cents(month.darf):
        warnings.append("PAID_AMOUNT_DIFFERS")
    if month.excluded:
        warnings.append("EXCLUDED_ASSETS")
    return warnings


def _month_fields(
    month: TaxMonth, payments: dict[date, DarfPaymentRecord], today: date
) -> dict[str, object]:
    paid = payments.get(month.month)
    return {
        "month": month.month,
        "stock_sales": month.stock_sales,
        "comum_result": month.comum.result,
        "comum_tax": month.comum.tax,
        "fii_result": month.fii.result,
        "fii_tax": month.fii.tax,
        "irrf": month.irrf,
        "darf": month.darf,
        "carried_out": month.carried_out,
        "due_date": month.due_date,
        "status": _status(month, paid, today),
        "paid_on": paid.paid_on if paid else None,
        "paid_amount": paid.amount if paid else None,
        "warnings": month_warnings(month, paid),
    }


def _group_out(group: GroupMonth) -> TaxGroupOut:
    return TaxGroupOut(**vars(group))


def calculated_months(
    session: SessionDep, user_id: int, events: EventsDep, year: int, today: date
) -> list[TaxMonth]:
    """The months through the end of `year`, never past today."""
    until = min(date(year, 12, 31), today)
    return repository.get_monthly_tax(session, user_id, events, until)


@router.get("/settings")
def get_tax_settings(session: SessionDep, user: UserDep) -> TaxSettingsOut:
    opening = repository.get_opening_balance(session, user.id)
    if opening is None:
        return TaxSettingsOut(start_month=None, comum_loss=ZERO, fii_loss=ZERO)
    return TaxSettingsOut(
        start_month=opening.start, comum_loss=opening.comum_loss, fii_loss=opening.fii_loss
    )


@router.put(
    "/settings",
    responses={422: {"model": ErrorOut, "description": "Invalid start month or loss"}},
)
def put_tax_settings(payload: TaxSettingsIO, session: SessionDep, user: UserDep) -> TaxSettingsOut:
    opening = OpeningBalance(payload.start_month, payload.comum_loss, payload.fii_loss)
    try:
        repository.set_opening_balance(session, user.id, opening)
    except ValueError as e:
        raise api_error(422, "INVALID_TAX_SETTINGS", e) from e
    return TaxSettingsOut(
        start_month=opening.start, comum_loss=opening.comum_loss, fii_loss=opening.fii_loss
    )


@router.put(
    "/classes/{ticker}",
    responses={404: {"model": ErrorOut, "description": "Ticker never traded"}},
)
def put_tax_class(
    ticker: str, payload: TaxClassIn, session: SessionDep, user: UserDep
) -> TaxClassOut:
    """Correct how a ticker is taxed, e.g. an ETF that is really fixed income."""
    ticker = ticker.strip().upper()
    if ticker not in repository.tax_classes(session, user.id):
        raise api_error(404, "TICKER_NOT_TRADED", ValueError(f"{ticker} was never traded"))
    repository.set_tax_class(session, user.id, ticker, payload.tax_class)
    return TaxClassOut(ticker=ticker, tax_class=payload.tax_class)


@router.put(
    "/darf/{year}/{month}",
    responses={
        404: {"model": ErrorOut, "description": "Month not calculated"},
        422: {"model": ErrorOut, "description": "Nothing to pay in that month"},
    },
)
def mark_darf_paid(
    year: Year,
    month: MonthNumber,
    payload: DarfPaymentIn,
    session: SessionDep,
    user: UserDep,
    events: EventsDep,
    today: TodayDep,
) -> TaxMonthOut:
    first = date(year, month, 1)
    tax_month = _find(calculated_months(session, user.id, events, year, today), first)
    if tax_month.darf == 0:
        raise api_error(422, "NOTHING_TO_PAY", ValueError("this month has no DARF to pay"))
    repository.mark_darf_paid(session, user.id, first, payload.paid_on, cents(tax_month.darf))
    payments = repository.darf_payments(session, user.id)
    return TaxMonthOut(**_month_fields(tax_month, payments, today))


@router.delete(
    "/darf/{year}/{month}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unmark_darf_paid(year: Year, month: MonthNumber, session: SessionDep, user: UserDep) -> None:
    repository.unmark_darf_paid(session, user.id, date(year, month, 1))


@router.get("/{year}")
def tax_year(
    year: Year, session: SessionDep, user: UserDep, events: EventsDep, today: TodayDep
) -> TaxYearOut:
    calculated = calculated_months(session, user.id, events, year, today)
    payments = repository.darf_payments(session, user.id)
    months = [m for m in calculated if m.month.year == year]
    # Losses at the end of the year: from the last month calculated up to it.
    last = calculated[-1] if calculated else None
    return TaxYearOut(
        year=year,
        months=[TaxMonthOut(**_month_fields(m, payments, today)) for m in months],
        comum_loss_end=last.comum.loss_after if last else ZERO,
        fii_loss_end=last.fii.loss_after if last else ZERO,
        start_month=calculated[0].month if calculated else None,
    )


@router.get(
    "/{year}/{month}",
    responses={404: {"model": ErrorOut, "description": "Month not calculated"}},
)
def tax_month_detail(
    year: Year,
    month: MonthNumber,
    session: SessionDep,
    user: UserDep,
    events: EventsDep,
    today: TodayDep,
) -> TaxMonthDetailOut:
    tax_month = _find(
        calculated_months(session, user.id, events, year, today), date(year, month, 1)
    )
    payments = repository.darf_payments(session, user.id)
    classes = repository.tax_classes(session, user.id)
    sales = [
        TaxSaleOut(
            ticker=s.ticker,
            tax_class=classes[s.ticker],
            date=s.date,
            quantity=s.quantity,
            sale_value=s.sale_value,
            cost=s.cost,
            fees=s.fees,
            result=s.result,
            group=tax_group(classes[s.ticker]),
        )
        for s in tax_month.sales
    ]
    return TaxMonthDetailOut(
        **_month_fields(tax_month, payments, today),
        sales=sales,
        comum=_group_out(tax_month.comum),
        fii=_group_out(tax_month.fii),
        irrf_used=tax_month.irrf_used,
        irrf_carry=tax_month.irrf_carry,
        carried_in=tax_month.carried_in,
        stock_exempt=tax_month.stock_exempt,
    )


def _find(months: list[TaxMonth], first: date) -> TaxMonth:
    for tax_month in months:
        if tax_month.month == first:
            return tax_month
    raise api_error(404, "MONTH_NOT_CALCULATED", ValueError(f"{first:%Y-%m} was not calculated"))
