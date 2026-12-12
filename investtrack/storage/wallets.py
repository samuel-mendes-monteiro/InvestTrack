"""Each user's goal wallets: create, rename, set the goal, delete.

Geral is not a row (rows with wallet_id NULL are in Geral), so it can't be
created, renamed or deleted, and no wallet may be called "Geral". Names
are compared stripped and case-insensitively. Another user's wallet
behaves exactly like a missing one (WalletNotFoundError).
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from investtrack.storage.events import NO_EVENTS, EventSource
from investtrack.storage.models import (
    FixedIncomeRecord,
    IncomeRecord,
    OperationRecord,
    TreasuryRecord,
    Wallet,
)
from investtrack.storage.repository import check_tickers, list_operations

MAX_NAME = 40  # the column's length
GERAL = "Geral"


class WalletNotFoundError(LookupError):
    def __init__(self, wallet_id: int):
        self.wallet_id = wallet_id
        super().__init__(f"wallet {wallet_id} not found")


class WalletNameTakenError(ValueError):
    def __init__(self, name: str):
        self.name = name
        super().__init__(f"a wallet called {name!r} already exists")


class InvalidGoalError(ValueError):
    """A goal needs both an amount (> 0) and a month, or neither."""


def list_wallets(session: Session, user_id: int) -> list[Wallet]:
    """In creation order."""
    return list(
        session.scalars(select(Wallet).where(Wallet.user_id == user_id).order_by(Wallet.id))
    )


def get_wallet(session: Session, user_id: int, wallet_id: int) -> Wallet:
    record = session.get(Wallet, wallet_id)
    if record is None or record.user_id != user_id:
        raise WalletNotFoundError(wallet_id)
    return record


def _checked_name(session: Session, user_id: int, name: str, wallet_id: int | None) -> str:
    """The stripped name, if no other wallet of the user (nor Geral) has it."""
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise ValueError(f"a wallet's name has 1 to {MAX_NAME} characters")
    key = name.casefold()
    if key == GERAL.casefold() or any(
        w.name.casefold() == key for w in list_wallets(session, user_id) if w.id != wallet_id
    ):
        raise WalletNameTakenError(name)
    return name


def _checked_goal(amount: Decimal | None, month: date | None) -> tuple[Decimal | None, date | None]:
    """The goal with its month as the 1st; (None, None) is no goal."""
    if amount is None and month is None:
        return None, None
    if amount is None or month is None:
        raise InvalidGoalError("a goal needs both an amount and a month")
    if amount <= 0:
        raise InvalidGoalError("a goal's amount must be greater than zero")
    return amount, month.replace(day=1)


def create_wallet(
    session: Session,
    user_id: int,
    name: str,
    goal_amount: Decimal | None,
    goal_month: date | None,
) -> Wallet:
    """Raises ValueError (name length), WalletNameTakenError or InvalidGoalError."""
    name = _checked_name(session, user_id, name, None)
    goal_amount, goal_date = _checked_goal(goal_amount, goal_month)
    record = Wallet(
        user_id=user_id,
        name=name,
        goal_amount=goal_amount,
        goal_date=goal_date,
        created_at=datetime.now(UTC),
    )
    session.add(record)
    session.commit()
    return record


def update_wallet(
    session: Session,
    user_id: int,
    wallet_id: int,
    name: str,
    goal_amount: Decimal | None,
    goal_month: date | None,
) -> Wallet:
    """Replace the name and the goal (both None clears it). Same errors as create."""
    record = get_wallet(session, user_id, wallet_id)
    name = _checked_name(session, user_id, name, wallet_id)
    record.goal_amount, record.goal_date = _checked_goal(goal_amount, goal_month)
    record.name = name
    session.commit()
    return record


def delete_wallet(
    session: Session, user_id: int, wallet_id: int, events: EventSource = NO_EVENTS
) -> None:
    """Move everything in the wallet to Geral's own rows, then delete it.

    Merging two valid buckets never sells more than held, but stock events
    are shared out across buckets with the leftover shares going to the
    largest fractions, so in theory a merge could move a leftover share
    away from another wallet that already sold it. The tickers are checked
    anyway; if that ever raises, nothing changes.
    """
    record = get_wallet(session, user_id, wallet_id)
    tickers = {r.asset.ticker for r in list_operations(session, user_id, wallet_id=wallet_id)}
    for model in (OperationRecord, IncomeRecord, FixedIncomeRecord, TreasuryRecord):
        session.execute(
            update(model)
            .where(model.user_id == user_id, model.wallet_id == wallet_id)
            .values(wallet_id=None)
        )
    session.delete(record)
    try:
        check_tickers(session, user_id, tickers, events)
    except Exception:
        session.rollback()
        raise
    session.commit()
