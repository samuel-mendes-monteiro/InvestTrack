"""Goal wallets (carteiras por objetivo): the list with each goal's progress,
and creating, editing and deleting a wallet.

Geral is not a wallet here: it is the absence of one (`wallet_id` null).
"""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, status

from investtrack.api.deps import (
    EventsDep,
    MarketDep,
    PricesDep,
    SessionDep,
    TodayDep,
    UserDep,
)
from investtrack.api.errors import api_error
from investtrack.api.schemas import ErrorOut, WalletIn, WalletOut
from investtrack.api.views import current_value
from investtrack.core.goals import goal_progress
from investtrack.core.portfolio import InsufficientPositionError
from investtrack.storage import wallets
from investtrack.storage.models import Wallet

router = APIRouter(prefix="/wallets", tags=["wallets"])

NOT_FOUND = {404: {"model": ErrorOut, "description": "Wallet not found"}}
WRITE_ERRORS = {
    409: {"model": ErrorOut, "description": "Another wallet (or Geral) has that name"},
    422: {"model": ErrorOut, "description": "Invalid name, or a goal missing its amount or month"},
}


def wallet_out(wallet: Wallet, current: Decimal | None, today: date) -> WalletOut:
    """The wallet with its goal's progress; the progress fields are null without a goal."""
    progress = (
        goal_progress(current, wallet.goal_amount, wallet.goal_date, today)
        if wallet.goal_amount is not None and wallet.goal_date is not None
        else None
    )
    return WalletOut(
        id=wallet.id,
        name=wallet.name,
        goal_amount=wallet.goal_amount,
        goal_month=wallet.goal_date,
        current=current,
        left=progress.left if progress else None,
        progress=progress.progress if progress else None,
        months_left=progress.months_left if progress else None,
        reached=progress.reached if progress else None,
        past_deadline=progress.past_deadline if progress else None,
    )


def name_only(wallet: Wallet) -> WalletOut:
    """The wallet without valuing it: progress fields null, the tags false."""
    return WalletOut(
        id=wallet.id,
        name=wallet.name,
        goal_amount=wallet.goal_amount,
        goal_month=wallet.goal_date,
        current=None,
        left=None,
        progress=None,
        months_left=None,
        reached=False,
        past_deadline=False,
    )


@router.get("")
def list_wallets(
    session: SessionDep,
    user: UserDep,
    prices: PricesDep,
    events: EventsDep,
    market: MarketDep,
    background: BackgroundTasks,
    today: TodayDep,
    progress: bool = True,
) -> list[WalletOut]:
    """Every wallet in creation order, each with what it is worth today.

    Valuing a wallet replays its whole history at today's quotes. Screens that
    only need the names (the picker, the "move to" lists) ask with
    `progress=false`: nothing is valued, `current`, `left`, `progress` and
    `months_left` come back null and `reached` and `past_deadline` false.
    """
    found = wallets.list_wallets(session, user.id)
    if not progress:
        return [name_only(w) for w in found]
    return [
        wallet_out(
            w, current_value(session, user.id, prices, events, market, background, w.id), today
        )
        for w in found
    ]


def saved(write, *args) -> Wallet:
    """Run a create or update, its errors turned into API errors."""
    try:
        return write(*args)
    except wallets.WalletNotFoundError as e:
        raise api_error(404, "WALLET_NOT_FOUND", e) from e
    except wallets.WalletNameTakenError as e:  # before ValueError: both are subclasses
        raise api_error(409, "WALLET_NAME_TAKEN", e) from e
    except wallets.InvalidGoalError as e:
        raise api_error(422, "INVALID_GOAL", e) from e
    except ValueError as e:  # the name, empty once stripped
        raise api_error(422, "INVALID_WALLET", e) from e


@router.post("", status_code=status.HTTP_201_CREATED, responses=WRITE_ERRORS)
def create_wallet(
    payload: WalletIn,
    session: SessionDep,
    user: UserDep,
    prices: PricesDep,
    events: EventsDep,
    market: MarketDep,
    background: BackgroundTasks,
    today: TodayDep,
) -> WalletOut:
    """A new, empty wallet. A goal has both an amount and a month, or neither."""
    wallet = saved(
        wallets.create_wallet,
        session,
        user.id,
        payload.name,
        payload.goal_amount,
        payload.goal_month,
    )
    return wallet_out(
        wallet,
        current_value(session, user.id, prices, events, market, background, wallet.id),
        today,
    )


@router.put("/{wallet_id}", responses={**NOT_FOUND, **WRITE_ERRORS})
def update_wallet(
    wallet_id: int,
    payload: WalletIn,
    session: SessionDep,
    user: UserDep,
    prices: PricesDep,
    events: EventsDep,
    market: MarketDep,
    background: BackgroundTasks,
    today: TodayDep,
) -> WalletOut:
    """Replace the name and the goal; a goal left out is cleared."""
    wallet = saved(
        wallets.update_wallet,
        session,
        user.id,
        wallet_id,
        payload.name,
        payload.goal_amount,
        payload.goal_month,
    )
    return wallet_out(
        wallet,
        current_value(session, user.id, prices, events, market, background, wallet.id),
        today,
    )


@router.delete(
    "/{wallet_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **NOT_FOUND,
        422: {"model": ErrorOut, "description": "Merging into Geral would break a position"},
    },
)
def delete_wallet(wallet_id: int, session: SessionDep, user: UserDep, events: EventsDep) -> None:
    """Delete a wallet; everything in it moves to Geral."""
    try:
        wallets.delete_wallet(session, user.id, wallet_id, events)
    except wallets.WalletNotFoundError as e:
        raise api_error(404, "WALLET_NOT_FOUND", e) from e
    # Shouldn't happen (two valid buckets merge into a valid one), but a
    # stock event's leftover share could in theory move; nothing changes then.
    except InsufficientPositionError as e:
        raise api_error(422, "INSUFFICIENT_POSITION", e) from e
