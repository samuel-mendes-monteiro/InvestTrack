"""Accounts and sessions: register, log in and out, password, deletion."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Request, Response, status

from investtrack.api.deps import SESSION_COOKIE, SessionDep, UserDep, client_ip, session_token
from investtrack.api.emails import password_reset_email
from investtrack.api.errors import api_error
from investtrack.api.schemas import (
    AccountDeletion,
    Credentials,
    DataExport,
    ErrorOut,
    ExportAssetTypeOverride,
    ExportBonusCost,
    ExportCnpjOverride,
    ExportDarfPayment,
    ExportFixedIncome,
    ExportIncome,
    ExportPartialRedemption,
    ExportTaxSettings,
    ExportTreasury,
    ExportTreasurySale,
    ExportWallet,
    PasswordChange,
    PasswordReset,
    PasswordResetRequest,
    SessionOut,
    UserOut,
)
from investtrack.api.views import operation_out, user_out
from investtrack.sources.email import Email, EmailUnavailableError, Mailer
from investtrack.storage import repository
from investtrack.storage import treasury as treasury_repo
from investtrack.storage.auth import (
    EmailTakenError,
    InvalidCredentialsError,
    InvalidEmailError,
    InvalidResetTokenError,
    TooManyAttemptsError,
    WeakPasswordError,
)
from investtrack.storage.wallets import list_wallets

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


def drop_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict")


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"model": ErrorOut, "description": "Email already registered"},
        422: {"model": ErrorOut, "description": "Invalid email or weak password"},
        429: {"model": ErrorOut, "description": "Too many sign-ups from this address"},
    },
)
def register(payload: Credentials, session: SessionDep, request: Request) -> UserOut:
    """Create an account. The first account adopts data from before v0.5."""
    try:
        user = request.app.state.auth.register(
            session, payload.email, payload.password, client_ip(request)
        )
    except EmailTakenError as e:
        raise api_error(409, "EMAIL_TAKEN", e) from e
    except InvalidEmailError as e:
        raise api_error(422, "INVALID_EMAIL", e) from e
    except WeakPasswordError as e:
        raise api_error(422, "WEAK_PASSWORD", e) from e
    except TooManyAttemptsError as e:
        raise api_error(429, "TOO_MANY_SIGNUPS", e) from e
    return user_out(user)


@router.post(
    "/login",
    responses={
        401: {"model": ErrorOut, "description": "Wrong email or password"},
        429: {"model": ErrorOut, "description": "Too many failed attempts"},
    },
)
def login(
    payload: Credentials, session: SessionDep, request: Request, response: Response
) -> SessionOut:
    try:
        token, expires = request.app.state.auth.login(
            session, payload.email, payload.password, client_ip(request)
        )
    except InvalidCredentialsError as e:
        raise api_error(401, "INVALID_CREDENTIALS", e) from e
    except TooManyAttemptsError as e:
        raise api_error(429, "TOO_MANY_ATTEMPTS", e) from e
    response.set_cookie(
        SESSION_COOKIE,
        token,
        expires=expires,
        httponly=True,
        samesite="strict",
        # Only over HTTPS when the site is on HTTPS (always, deployed);
        # plain http://localhost in development would otherwise drop it.
        secure=request.url.scheme == "https",
        path="/api",  # only the API needs it, not every asset request
    )
    return SessionOut(expires_at=expires)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(session: SessionDep, user: UserDep, request: Request, response: Response) -> None:
    request.app.state.auth.logout(session, session_token(request))
    drop_session_cookie(response)


@router.get("/me")
def me(user: UserDep) -> UserOut:
    return user_out(user)


@router.get("/export")
def export(session: SessionDep, user: UserDep, response: Response) -> DataExport:
    """Everything the account entered, as a JSON file to download.

    The copy of their data the LGPD (art. 18, II and V) gives every user.
    Never the password hash or sessions: they are secrets, not the user's data.
    """
    now = datetime.now(UTC)
    # attachment: the browser saves the file instead of showing the JSON.
    response.headers["Content-Disposition"] = (
        f'attachment; filename="investtrack-{now:%Y-%m-%d}.json"'
    )
    return DataExport(
        exported_at=now,
        account=user_out(user),
        wallets=[
            ExportWallet(id=w.id, name=w.name, goal_amount=w.goal_amount, goal_month=w.goal_date)
            for w in list_wallets(session, user.id)
        ],
        operations=[operation_out(r) for r in repository.list_operations(session, user.id)],
        incomes=[
            ExportIncome(
                ticker=r.asset.ticker,
                income_type=r.income_type,
                date=r.date,
                amount=r.amount,
                tax=r.tax,
                wallet_id=r.wallet_id,
            )
            for r in repository.list_incomes(session, user.id)
        ],
        fixed_income=[
            ExportFixedIncome(
                name=r.name,
                product=r.product,
                indexer=r.indexer,
                rate=r.rate,
                start=r.start,
                maturity=r.maturity,
                amount=r.amount,
                redeemed_on=r.redeemed_on,
                issuer_cnpj=r.issuer_cnpj,
                partial_redemptions=[
                    ExportPartialRedemption(date=w.date, gross=w.gross)
                    for w in r.partial_redemptions
                ],
                wallet_id=r.wallet_id,
            )
            for r in repository.list_fixed_income(session, user.id)
        ],
        treasury=[
            ExportTreasury(
                kind=r.kind,
                maturity=r.maturity,
                start=r.start,
                quantity=r.quantity,
                unit_price=r.unit_price,
                rate=r.rate,
                broker_cnpj=r.broker_cnpj,
                sales=[
                    ExportTreasurySale(date=s.date, quantity=s.quantity, unit_price=s.unit_price)
                    for s in r.sales
                ],
                wallet_id=r.wallet_id,
            )
            for r in treasury_repo.list_treasury(session, user.id)
        ],
        bonus_costs=[
            ExportBonusCost(ticker=ticker, record_date=day, unit_cost=cost)
            for (ticker, day), cost in sorted(repository.bonus_costs(session, user.id).items())
        ],
        tax_settings=(
            ExportTaxSettings(
                start_month=opening.start,
                comum_loss=opening.comum_loss,
                fii_loss=opening.fii_loss,
            )
            if (opening := repository.get_opening_balance(session, user.id))
            else None
        ),
        darf_payments=[
            ExportDarfPayment(month=month, paid_on=p.paid_on, amount=p.amount)
            for month, p in sorted(repository.darf_payments(session, user.id).items())
        ],
        asset_type_overrides=[
            ExportAssetTypeOverride(ticker=ticker, tax_class=cls.value)
            for ticker, cls in sorted(repository.tax_overrides(session, user.id).items())
        ],
        cnpj_overrides=[
            ExportCnpjOverride(ticker=ticker, cnpj=cnpj)
            for ticker, cnpj in sorted(repository.cnpj_overrides(session, user.id).items())
        ],
    )


@router.post(
    "/delete-account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        # 403, not 401: a 401 means "no session", and the app would log out.
        403: {"model": ErrorOut, "description": "Wrong password"},
        429: {"model": ErrorOut, "description": "Too many failed attempts"},
    },
)
def delete_account(
    payload: AccountDeletion,
    session: SessionDep,
    user: UserDep,
    request: Request,
    response: Response,
) -> None:
    """Delete the account and all of its data. There is no undo."""
    try:
        request.app.state.auth.delete_account(session, user, payload.password, client_ip(request))
    except InvalidCredentialsError as e:
        raise api_error(403, "WRONG_PASSWORD", e) from e
    except TooManyAttemptsError as e:
        raise api_error(429, "TOO_MANY_ATTEMPTS", e) from e
    drop_session_cookie(response)


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        # 403, not 401: a 401 means "no session", and the app would log out.
        403: {"model": ErrorOut, "description": "Wrong current password"},
        422: {"model": ErrorOut, "description": "Weak new password"},
        429: {"model": ErrorOut, "description": "Too many failed attempts"},
    },
)
def change_password(
    payload: PasswordChange, session: SessionDep, user: UserDep, request: Request
) -> None:
    """Change the password. Every other session of this account is ended."""
    try:
        request.app.state.auth.change_password(
            session,
            user,
            session_token(request),
            payload.current_password,
            payload.new_password,
            client_ip(request),
        )
    except InvalidCredentialsError as e:
        raise api_error(403, "WRONG_PASSWORD", e) from e
    except WeakPasswordError as e:
        raise api_error(422, "WEAK_PASSWORD", e) from e
    except TooManyAttemptsError as e:
        raise api_error(429, "TOO_MANY_ATTEMPTS", e) from e


def send_quietly(mailer: Mailer, email: Email) -> None:
    """Runs after the response is gone, so a failure can't reach the client
    (who must not learn whether the account exists anyway): log it."""
    try:
        mailer.send(email)
    except EmailUnavailableError:
        logger.exception("could not send the password reset email")


@router.post(
    "/password-reset",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={429: {"model": ErrorOut, "description": "Too many reset requests"}},
)
def request_password_reset(
    payload: PasswordResetRequest,
    session: SessionDep,
    request: Request,
    background: BackgroundTasks,
) -> None:
    """Email a link to set a new password.

    Always 204, whether the email has an account or not: otherwise this
    would tell anyone which emails are registered. The email is sent after
    the response, so the time taken doesn't tell either.
    """
    try:
        found = request.app.state.auth.request_password_reset(
            session, payload.email, client_ip(request)
        )
    except TooManyAttemptsError as e:
        raise api_error(429, "TOO_MANY_RESET_REQUESTS", e) from e
    if found:
        email, token = found
        # In the fragment (#), not the query (?): browsers never send the
        # fragment to a server, so the token stays out of access logs and
        # of the Referer header. The page reads it and sends it in a POST.
        link = f"{request.app.state.public_url}/redefinir-senha#token={token}"
        background.add_task(
            send_quietly, request.app.state.mailer, password_reset_email(email, link)
        )


@router.post(
    "/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorOut, "description": "Unknown, expired or used link"},
        422: {"model": ErrorOut, "description": "Weak new password"},
    },
)
def reset_password(payload: PasswordReset, session: SessionDep, request: Request) -> None:
    """Set the new password. Every session of the account ends, so the user
    logs in again with it."""
    try:
        request.app.state.auth.reset_password(session, payload.token, payload.new_password)
    except WeakPasswordError as e:
        raise api_error(422, "WEAK_PASSWORD", e) from e
    except InvalidResetTokenError as e:
        raise api_error(400, "INVALID_RESET_TOKEN", e) from e
