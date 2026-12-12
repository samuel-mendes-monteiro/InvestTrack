"""Tesouro Direto purchases and their sales, as the user typed them.

Values are never stored: they come from the daily prices (market_data).
Every change is validated by building the domain object first, so a sale
that no longer fits (more units than held) saves nothing.
"""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from investtrack.core.cnpj import normalize_cnpj
from investtrack.core.treasury import Sale, Title, Treasury
from investtrack.storage.models import TreasuryRecord, TreasurySaleRecord


class TreasuryNotFoundError(LookupError):
    def __init__(self, investment_id: int):
        self.investment_id = investment_id
        super().__init__(f"Tesouro purchase {investment_id} not found")


class TreasurySaleNotFoundError(LookupError):
    def __init__(self, sale_id: int):
        self.sale_id = sale_id
        super().__init__(f"Tesouro sale {sale_id} not found")


def treasury_to_domain(record: TreasuryRecord) -> Treasury:
    return Treasury(
        title=Title(record.kind, record.maturity),
        start=record.start,
        quantity=record.quantity,
        unit_price=record.unit_price,
        sales=tuple(Sale(s.date, s.quantity, s.unit_price) for s in record.sales),
    )


def list_treasury(
    session: Session, user_id: int, *, wallet_id: int | None = None
) -> list[TreasuryRecord]:
    stmt = (
        select(TreasuryRecord)
        .where(TreasuryRecord.user_id == user_id)
        .order_by(TreasuryRecord.start, TreasuryRecord.id)
    )
    if wallet_id is not None:
        stmt = stmt.where(TreasuryRecord.wallet_id == wallet_id)
    return list(session.scalars(stmt))


def add_treasury(
    session: Session,
    user_id: int,
    investment: Treasury,
    rate: Decimal | None,
    *,
    bucket: int | None = None,
) -> TreasuryRecord:
    record = TreasuryRecord(
        user_id=user_id,
        wallet_id=bucket,
        kind=investment.title.kind,
        maturity=investment.title.maturity,
        start=investment.start,
        quantity=investment.quantity,
        unit_price=investment.unit_price,
        rate=rate,
    )
    session.add(record)
    session.commit()
    return record


def get_treasury(session: Session, user_id: int, investment_id: int) -> TreasuryRecord:
    record = session.get(TreasuryRecord, investment_id)
    if record is None or record.user_id != user_id:
        raise TreasuryNotFoundError(investment_id)
    return record


def update_treasury(
    session: Session, user_id: int, investment_id: int, edited: Treasury, rate: Decimal | None
) -> TreasuryRecord:
    """Change what was typed. The sales stay and must still fit (raises if not)."""
    record = get_treasury(session, user_id, investment_id)
    candidate = replace(edited, sales=treasury_to_domain(record).sales)  # validates
    record.kind = candidate.title.kind
    record.maturity = candidate.title.maturity
    record.start = candidate.start
    record.quantity = candidate.quantity
    record.unit_price = candidate.unit_price
    record.rate = rate
    session.commit()
    return record


def add_treasury_sale(
    session: Session, user_id: int, investment_id: int, sale: Sale
) -> TreasuryRecord:
    """Raises ValueError (outside the period) or SaleTooLargeError; then nothing is saved."""
    record = get_treasury(session, user_id, investment_id)
    current = treasury_to_domain(record)
    replace(current, sales=current.sales + (sale,))  # validates
    record.sales.append(
        TreasurySaleRecord(date=sale.day, quantity=sale.quantity, unit_price=sale.unit_price)
    )
    session.commit()
    return record


def delete_treasury_sale(
    session: Session, user_id: int, investment_id: int, sale_id: int
) -> TreasuryRecord:
    """Always allowed: selling less never leaves too little for a later sale."""
    record = get_treasury(session, user_id, investment_id)
    match = [s for s in record.sales if s.id == sale_id]
    if not match:
        raise TreasurySaleNotFoundError(sale_id)
    record.sales.remove(match[0])  # delete-orphan deletes the row
    session.commit()
    return record


def move_treasury(session: Session, user_id: int, investment_id: int, bucket: int | None) -> None:
    """Always allowed: a purchase depends on nothing else."""
    get_treasury(session, user_id, investment_id).wallet_id = bucket
    session.commit()


def delete_treasury(session: Session, user_id: int, investment_id: int) -> None:
    session.delete(get_treasury(session, user_id, investment_id))
    session.commit()


def set_broker_cnpj(session: Session, user_id: int, investment_id: int, cnpj: str | None) -> None:
    """The broker's CNPJ (the paying source in the IRPF report); None clears it."""
    record = get_treasury(session, user_id, investment_id)
    record.broker_cnpj = None if cnpj is None else normalize_cnpj(cnpj)
    session.commit()


def first_start(records: list[TreasuryRecord]) -> date | None:
    return min((r.start for r in records), default=None)
