"""Shapes of the JSON that goes in and out of the API (Pydantic).

Decimals are sent as JSON strings ("35.10"), not numbers, so a client
never has to parse money into a float.
"""

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    PlainSerializer,
    ValidationInfo,
    field_validator,
)

from investtrack.core.fixed_income import Indexer, Product
from investtrack.core.income import IncomeSource, IncomeType
from investtrack.core.portfolio import AssetType, OpType, StockEventType
from investtrack.core.tax import TaxClass, TaxGroup
from investtrack.core.treasury import TitleKind

# For classes with a field named "date": inside them that name means the
# field's default, not the type, once annotations are evaluated.
Day = date


def _round2(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# Calculations keep full precision; values are rounded only when sent out.
Money = Annotated[Decimal, PlainSerializer(_round2, return_type=str, when_used="json")]


def _not_in_the_future(value: date) -> date:
    if value > date.today():
        raise ValueError("date cannot be in the future")
    return value


# Shared by operations and income: a reusable type instead of a copied validator.
PastDate = Annotated[date, AfterValidator(_not_in_the_future)]


class OperationCreate(BaseModel):
    ticker: str = Field(min_length=1, max_length=12, examples=["PETR4"])
    op_type: OpType
    date: PastDate
    quantity: Decimal = Field(gt=0, examples=["100"])
    price: Decimal = Field(ge=0, examples=["30.50"])
    fees: Decimal = Field(default=Decimal("0"), ge=0, examples=["4.90"])
    asset_type: AssetType = Field(
        default=AssetType.STOCK, description="Only used the first time a ticker appears"
    )
    wallet_id: int | None = Field(
        default=None,
        description="Goal wallet; null for Geral. When editing, leaving it out keeps the wallet",
    )


class IncomeCreate(BaseModel):
    ticker: str = Field(min_length=1, max_length=12, examples=["ITSA4"])
    income_type: IncomeType
    date: PastDate = Field(description="Payment date")
    amount: Decimal = Field(gt=0, description="Gross total received", examples=["120.50"])
    tax: Decimal = Field(
        default=Decimal("0"), ge=0, description="Withheld at source", examples=["18.08"]
    )
    wallet_id: int | None = Field(default=None, description="Goal wallet; null for Geral")

    @field_validator("tax")
    @classmethod
    def tax_not_above_amount(cls, value: Decimal, info: ValidationInfo) -> Decimal:
        # "amount" is missing from info.data if it failed its own validation.
        amount = info.data.get("amount")
        if amount is not None and value > amount:
            raise ValueError("tax cannot be larger than the amount")
        return value


class IncomeOut(BaseModel):
    id: int | None = Field(description="Only manual entries have an id (and can be deleted)")
    source: IncomeSource
    ticker: str
    income_type: IncomeType
    # No Field() here: "date = Field(...)" would shadow the type for the fields below.
    date: date  # payment date
    pending: bool = Field(description="True if the payment date hasn't arrived yet")
    amount: Decimal
    tax: Decimal
    net: Decimal
    record_date: date | None = Field(description="Data com (computed income only)")
    quantity: Decimal | None = Field(description="Shares held on the record date")
    rate: Decimal | None = Field(description="Gross value per share")
    wallet_id: int | None = Field(description="Goal wallet of a manual entry; null for Geral")


class MonthlyIncomeOut(BaseModel):
    year: int
    month: int
    dividend: Money
    jcp: Money
    distribution: Money
    tax: Money
    net: Money


class Credentials(BaseModel):
    email: str = Field(max_length=254, examples=["ana@example.com"])
    password: str = Field(max_length=256)  # the length rules live in storage/auth.py


class UserOut(BaseModel):
    id: int
    email: str
    created_at: datetime = Field(description="When the account was created")


class AccountDeletion(BaseModel):
    password: str = Field(max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)  # the length rules live in storage/auth.py


class PasswordResetRequest(BaseModel):
    email: str = Field(max_length=254, examples=["ana@example.com"])


class PasswordReset(BaseModel):
    token: str = Field(max_length=100, description="From the link in the email")
    new_password: str = Field(max_length=256)  # the length rules live in storage/auth.py


class SessionOut(BaseModel):
    # The token itself goes only in the HttpOnly cookie, never in the body:
    # a script that can read responses still can't read the session.
    expires_at: datetime


class StockEventOut(BaseModel):
    ticker: str
    event_type: StockEventType
    record_date: date = Field(description="Applied at the end of this day")
    multiplier: Decimal = Field(description="Shares after = shares before x multiplier")
    quantity_before: Decimal
    quantity_after: Decimal
    unit_cost: Decimal | None = Field(
        description="Attributed cost per bonus share, None if not informed (counts as zero)"
    )


class BonusCostIn(BaseModel):
    unit_cost: Decimal = Field(ge=0, description="From the company's notice", examples=["7.82"])


class OperationOut(BaseModel):
    id: int
    ticker: str
    op_type: OpType
    date: PastDate
    quantity: Decimal
    price: Decimal
    fees: Decimal
    wallet_id: int | None = Field(description="Goal wallet; null for Geral")


class PositionOut(BaseModel):
    ticker: str
    quantity: Decimal
    avg_price: Money
    realized_profit: Money
    current_price: Money | None
    price_as_of: datetime | None = Field(description="When the price was fetched")
    price_stale: bool = Field(
        description="True if the quote source failed and an old price is shown"
    )
    invested: Money
    current_value: Money | None
    result: Money | None
    result_pct: Money | None
    income: Money = Field(description="Net income already received (dividends, JCP, distributions)")


class PortfolioTotals(BaseModel):
    invested: Money
    current_value: Money | None  # None if some open position has no price
    result: Money | None
    result_pct: Money | None
    realized_profit: Money
    income: Money
    income_pending: Money = Field(description="Announced income not paid yet")
    fixed_income: Money | None = Field(
        description="Net value of fixed income still invested; None while some value is unknown"
    )
    treasury: Money | None = Field(
        description="Net value of the Tesouro titles still held; None while some value is unknown"
    )


class PriceOut(BaseModel):
    ticker: str
    date: date  # the day the price is from: a close may be from before the day asked
    price: Money
    source: Literal["QUOTE", "CLOSE"] = Field(
        description="QUOTE: current price (brapi); CLOSE: official B3 close of that day"
    )


class PortfolioOut(BaseModel):
    positions: list[PositionOut]
    totals: PortfolioTotals
    syncing: bool = Field(
        description="CDI history is being downloaded; fixed income values may change or be unknown"
    )


class FixedIncomeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, examples=["CDB Banco X"])
    product: Product
    indexer: Indexer
    rate: Decimal = Field(
        gt=0,
        description="% of CDI (110), % per year (12.5), or % per year above IPCA (6.5)",
        examples=["110"],
    )
    start: PastDate
    maturity: date
    amount: Decimal = Field(gt=0, examples=["5000"])
    wallet_id: int | None = Field(
        default=None, description="Goal wallet; null for Geral. Ignored when editing"
    )


class RedeemIn(BaseModel):
    redeemed_on: PastDate | None = Field(description="None undoes an early redemption")


class PartialRedemptionIn(BaseModel):
    date: PastDate = Field(description="A business day after the start")
    gross: Decimal = Field(gt=0, description="Amount withdrawn, before taxes", examples=["1000"])


class PartialRedemptionOut(BaseModel):
    id: int
    date: date
    gross: Money
    iof: Money | None = Field(description="None until that day's CDI is known")
    ir: Money | None
    net: Money | None


class FixedIncomeOut(BaseModel):
    id: int
    name: str
    product: Product
    indexer: Indexer
    rate: Decimal
    start: date
    maturity: date
    amount: Money
    redeemed_on: date | None
    partial_redemptions: list[PartialRedemptionOut]
    principal: Money = Field(description="Amount invested still held, after partial redemptions")
    status: Literal["ACTIVE", "REDEEMED", "MATURED"]
    as_of: date | None = Field(description="Day of the values below; None until the CDI is known")
    estimated: bool = Field(
        description="IPCA+ only: uses the last published IPCA for months not out yet"
    )
    gross: Money | None
    iof: Money | None
    ir: Money | None
    net: Money | None
    gross_return: Money | None = Field(description="Gross return since the start, %")
    issuer_cnpj: str | None = Field(description="The bank's CNPJ, for the IRPF report")
    wallet_id: int | None = Field(description="Goal wallet; null for Geral")


class TreasuryCreate(BaseModel):
    kind: TitleKind
    maturity: date = Field(description="Identifies the title with its kind, e.g. 2035-05-15")
    start: PastDate = Field(description="Purchase date")
    quantity: Decimal = Field(gt=0, description="Units, in hundredths", examples=["1.5"])
    unit_price: Decimal = Field(gt=0, description="Price paid per unit", examples=["2598.40"])
    wallet_id: int | None = Field(
        default=None, description="Goal wallet; null for Geral. Ignored when editing"
    )


class TreasurySaleIn(BaseModel):
    date: PastDate = Field(description="After the purchase, until the maturity")
    quantity: Decimal = Field(gt=0, examples=["0.5"])
    unit_price: Decimal = Field(gt=0, description="Paid by the Tesouro per unit, before taxes")


class TreasurySaleOut(BaseModel):
    id: int
    date: date
    quantity: Decimal
    unit_price: Decimal
    gross: Money
    custody: Money
    iof: Money
    ir: Money
    net: Money


class CouponOut(BaseModel):
    date: date
    quantity: Decimal = Field(description="Units held the day before")
    gross: Money
    ir: Money
    net: Money
    estimated: bool = Field(description="IPCA+ only: uses an IPCA not published yet")


class TreasuryOut(BaseModel):
    id: int
    kind: TitleKind
    maturity: date
    label: str = Field(examples=["Tesouro IPCA+ 2035"])
    start: date
    quantity: Decimal = Field(description="Units bought")
    unit_price: Decimal
    rate: Decimal | None = Field(description="The Tesouro's rate on the purchase day, % a year")
    held: Decimal = Field(description="Units still held, after sales")
    status: Literal["ACTIVE", "SOLD", "MATURED"]
    as_of: date | None = Field(description="Day of the price used; None until prices are known")
    principal: Money = Field(description="Paid for the units still held")
    gross: Money | None
    custody: Money | None = Field(description="B3's custody accrued on the units held")
    iof: Money | None
    ir: Money | None
    net: Money | None
    gross_return: Money | None = Field(description="Gross return since the purchase, %")
    maturity_value: Money | None = Field(description="Tesouro Prefixado: R$ 1,000 per unit")
    price: Money | None = Field(description="The buy-back price per unit the value uses")
    sales: list[TreasurySaleOut]
    coupons: list[CouponOut]
    broker_cnpj: str | None = Field(description="The broker's CNPJ, for the IRPF report")
    wallet_id: int | None = Field(description="Goal wallet; null for Geral")


class TreasuryPricePoint(BaseModel):
    date: date
    pu_sell: Money = Field(description="Buy-back price per unit")
    rate_sell: Decimal | None = Field(description="The rate behind it, % a year")


class TreasuryChangesOut(BaseModel):
    day: Money | None = Field(description="% since the day before")
    month: Money | None = Field(description="% in 30 days")
    year: Money | None = Field(description="% in 12 months")


class TreasuryHistoryOut(BaseModel):
    label: str
    points: list[TreasuryPricePoint]
    changes: TreasuryChangesOut


class TreasuryTitleOut(BaseModel):
    kind: TitleKind
    maturity: date
    label: str
    pu_buy: Money = Field(description="Price per unit to buy that day")
    rate_buy: Decimal | None = Field(description="% a year (above IPCA or Selic for those)")


class PerformancePoint(BaseModel):
    date: date
    value: Money = Field(description="Portfolio value at the close")
    net_worth: Money = Field(
        description="Value at the close with fixed income net of taxes, as the portfolio shows it"
    )
    invested: Money = Field(
        description="Money put in minus taken out until this close, fees included"
    )
    twr: Money = Field(description="Cumulative time-weighted return, %")
    twr_price: Money = Field(description="The same without income: prices (and fees) only, %")
    cdi: Money | None = Field(description="CDI accumulated over the same period, %")
    ibovespa: Money | None = Field(description="Ibovespa return over the same period, %")


class PerformanceOut(BaseModel):
    syncing: bool = Field(description="Historical data is being downloaded; numbers may change")
    progress: float | None = Field(
        None,
        ge=0,
        le=1,
        description="Share of the download already stored, 0 to 1, by files; null when "
        "not downloading or not started yet",
    )
    start: date | None = Field(
        description="First trading day with a position, or the close a period starts from"
    )
    as_of: date | None = Field(description="Last day with official closing prices")
    twr: Money | None
    twr_price: Money | None = Field(
        None, description="The same return without income: from prices (and fees) only, %"
    )
    cdi: Money | None
    ibovespa: Money | None
    pct_of_cdi: Money | None = Field(description="TWR as a percentage of the CDI")
    pct_of_cdi_price: Money | None = Field(
        None, description="The price-only return as a percentage of the CDI"
    )
    points: list[PerformancePoint]
    invested_now: Money | None = Field(
        None,
        description="Money put in minus taken out until today, after the last close too; "
        "None while a redemption's value is unknown",
    )


class ElsewhereOut(BaseModel):
    wallet_id: int | None = Field(description="Null for Geral")
    quantity: Decimal = Field(description="Shares that bucket held at the end of the sale's day")


class ErrorDetail(BaseModel):
    code: str = Field(examples=["INSUFFICIENT_POSITION"])
    message: str = Field(description="English fallback text")
    ticker: str | None = None
    available: Decimal | None = None
    requested: Decimal | None = None
    income_date: Day | None = None
    first_buy: Day | None = None
    date: Day | None = Field(None, description="REDEMPTION_TOO_LARGE: the day asked for")
    retry_after: int | None = Field(None, description="TOO_MANY_ATTEMPTS: seconds to wait")
    elsewhere: list[ElsewhereOut] | None = Field(
        None, description="INSUFFICIENT_POSITION: what the other buckets of the ticker hold"
    )


class ErrorOut(BaseModel):
    detail: ErrorDetail


class ImportRowOut(BaseModel):
    line: int = Field(description="Row in the spreadsheet")
    status: Literal["NEW", "DUPLICATE", "CONFLICT", "REJECTED", "IMPORTED"] = Field(
        description="IMPORTED replaces NEW once the import is saved. CONFLICT: part of the "
        "trade is already entered; never imported, the user fixes it by hand"
    )
    date: date
    op_type: OpType
    ticker: str
    quantity: Decimal
    price: Decimal
    error: ErrorDetail | None = Field(description="Why a REJECTED row can't be imported")


class SkippedRowOut(BaseModel):
    line: int
    reason: Literal["UNSUPPORTED_MARKET", "UNKNOWN_TYPE", "UNREADABLE_ROW"]
    detail: str


class ImportOut(BaseModel):
    imported: bool = Field(description="False for a preview: nothing was saved")
    new: int
    duplicates: int
    rejected: int
    conflicts: int = Field(description="Rows already in the history, but in another wallet")
    skipped: int
    rows: list[ImportRowOut]
    skipped_rows: list[SkippedRowOut]


# --- goal wallets ---------------------------------------------------------------


class WalletIn(BaseModel):
    name: str = Field(min_length=1, max_length=40, examples=["Aposentadoria"])
    goal_amount: Decimal | None = Field(
        default=None, description="With goal_month, or both null for no goal", examples=["100000"]
    )
    goal_month: date | None = Field(
        default=None, description="Any day of the goal's month; stored as the 1st"
    )


class WalletOut(BaseModel):
    id: int
    name: str
    goal_amount: Money | None
    goal_month: date | None = Field(description="First day of the goal's month")
    current: Money | None = Field(
        description="Open positions at the quote plus active fixed income, net; "
        "null while a quote or a fixed income value is unknown, and with progress=false"
    )
    left: Money | None = Field(
        description="What is missing to the goal, never below 0; null with progress=false"
    )
    progress: Money | None = Field(
        description="current / goal, %; may pass 100; null with progress=false"
    )
    months_left: int | None = Field(
        description="Months until the goal month, both counted; 0 once it has passed; "
        "null with progress=false"
    )
    reached: bool | None = Field(description="false with progress=false")
    past_deadline: bool | None = Field(
        description="The goal month has passed, not reached; false with progress=false"
    )


class MoveIn(BaseModel):
    ids: list[int] = Field(min_length=1, description="Operations to move, all or none")
    wallet_id: int | None = Field(description="Where to; null for Geral")


class WalletTargetIn(BaseModel):
    wallet_id: int | None = Field(description="Where to; null for Geral")


# --- data export (LGPD art. 18) -----------------------------------------------
# What the account typed or imported, as stored: no computed values (positions,
# returns, B3's income), which change with prices and can be recalculated.


class ExportWallet(BaseModel):
    id: int
    name: str
    goal_amount: Decimal | None
    goal_month: date | None


class ExportIncome(BaseModel):
    ticker: str
    income_type: IncomeType
    date: date
    amount: Decimal
    tax: Decimal
    wallet_id: int | None


class ExportPartialRedemption(BaseModel):
    date: date
    gross: Decimal


class ExportFixedIncome(BaseModel):
    name: str
    product: Product
    indexer: Indexer
    rate: Decimal
    start: date
    maturity: date
    amount: Decimal
    redeemed_on: date | None
    issuer_cnpj: str | None
    partial_redemptions: list[ExportPartialRedemption]
    wallet_id: int | None


class ExportTreasurySale(BaseModel):
    date: date
    quantity: Decimal
    unit_price: Decimal


class ExportTreasury(BaseModel):
    kind: TitleKind
    maturity: date
    start: date
    quantity: Decimal
    unit_price: Decimal
    rate: Decimal | None
    broker_cnpj: str | None
    sales: list[ExportTreasurySale]
    wallet_id: int | None


class ExportBonusCost(BaseModel):
    ticker: str
    record_date: date
    unit_cost: Decimal


class ExportTaxSettings(BaseModel):
    start_month: date
    comum_loss: Decimal
    fii_loss: Decimal


class ExportDarfPayment(BaseModel):
    month: date
    paid_on: date
    amount: Decimal


class ExportAssetTypeOverride(BaseModel):
    ticker: str
    tax_class: str


class ExportCnpjOverride(BaseModel):
    ticker: str
    cnpj: str


class DataExport(BaseModel):
    exported_at: datetime
    account: UserOut
    wallets: list[ExportWallet]
    operations: list[OperationOut]
    incomes: list[ExportIncome] = Field(description="Manual entries only")
    fixed_income: list[ExportFixedIncome]
    treasury: list[ExportTreasury]
    bonus_costs: list[ExportBonusCost]
    tax_settings: ExportTaxSettings | None
    darf_payments: list[ExportDarfPayment]
    asset_type_overrides: list[ExportAssetTypeOverride]
    cnpj_overrides: list[ExportCnpjOverride]


TaxStatus = Literal["NO_TAX", "CARRIED", "PAID", "OVERDUE", "DUE"]
TaxWarning = Literal[
    "SAME_DAY_TRADES", "SALES_WITHOUT_FEES", "PAID_AMOUNT_DIFFERS", "EXCLUDED_ASSETS"
]


class TaxMonthOut(BaseModel):
    month: date = Field(description="First day of the month the sales were made in")
    stock_sales: Money = Field(description="Value of stock sales, for the R$ 20,000 exemption")
    comum_result: Money
    comum_tax: Money
    fii_result: Money
    fii_tax: Money
    irrf: Money = Field(description="Estimated IRRF of the month")
    darf: Money = Field(description="To pay, 0 when under R$ 10,00")
    carried_out: Money = Field(description="DARF under R$ 10,00 passed to the next month")
    due_date: date
    status: TaxStatus
    paid_on: date | None
    paid_amount: Money | None
    warnings: list[TaxWarning]


class TaxYearOut(BaseModel):
    year: int
    months: list[TaxMonthOut]
    comum_loss_end: Money = Field(description="Accumulated Comum loss at the end of the year")
    fii_loss_end: Money
    start_month: date | None = Field(description="First month calculated, None without data")


class TaxSaleOut(BaseModel):
    ticker: str
    tax_class: TaxClass
    date: Day
    quantity: Decimal
    sale_value: Money
    cost: Money
    fees: Money
    result: Money
    group: TaxGroup | None = Field(description="None for assets taxed at source")


class TaxGroupOut(BaseModel):
    result: Money
    loss_before: Money
    loss_used: Money
    loss_after: Money
    tax: Money


class TaxMonthDetailOut(TaxMonthOut):
    sales: list[TaxSaleOut]
    comum: TaxGroupOut
    fii: TaxGroupOut
    irrf_used: Money
    irrf_carry: Money = Field(description="IRRF left for later months of the same year")
    carried_in: Money = Field(description="DARF under R$ 10,00 from earlier months")
    stock_exempt: bool


class TaxSettingsIO(BaseModel):
    start_month: Day = Field(description="First day of the month the calculation starts")
    comum_loss: Decimal = Field(description="Loss to offset at the start, stocks/ETFs/BDRs")
    fii_loss: Decimal = Field(description="Loss to offset at the start, FIIs")


class TaxSettingsOut(BaseModel):
    start_month: Day | None
    comum_loss: Money
    fii_loss: Money


class DarfPaymentIn(BaseModel):
    paid_on: PastDate


class TaxClassIn(BaseModel):
    tax_class: TaxClass


class TaxClassOut(BaseModel):
    ticker: str
    tax_class: TaxClass


class CnpjIn(BaseModel):
    cnpj: str = Field(max_length=30, examples=["33.000.167/0001-01"])


class CnpjOut(BaseModel):
    ticker: str
    cnpj: str = Field(description="14 characters, without punctuation")


class IssuerCnpjIn(BaseModel):
    cnpj: str | None = Field(max_length=30, description="None clears it")


class AssetItemOut(BaseModel):
    ticker: str
    tax_class: TaxClass
    group: str
    code: str
    quantity_before: Decimal = Field(description="Quantity on 31/12 of the previous year")
    cost_before: Money
    quantity: Decimal = Field(description="Quantity on `end`")
    avg_price: Money
    cost: Money
    cnpj: str | None = Field(description="The user's correction, else B3's; None if unknown")
    cnpj_corrected: bool = Field(description="True when `cnpj` is the user's correction")
    name: str | None


class FixedIncomeItemOut(BaseModel):
    id: int
    name: str
    product: Product
    group: str
    code: str
    value_before: Money = Field(description="Gross, on 31/12 of the previous year")
    value: Money = Field(description="Gross, on `end`")
    estimated: bool
    cnpj: str | None = Field(description="The bank's, typed by the user")


class IncomeLineOut(BaseModel):
    line: str = Field(description="Line of the income sheet, e.g. '09'")
    cnpj: str | None = Field(description="The paying source's; None if unknown")
    cnpj_corrected: bool = Field(
        description="True when `cnpj` is the user's correction of the first ticker's"
    )
    name: str | None
    tickers: list[str]
    fixed_income_ids: list[int] = Field(
        description="Fixed-income investments whose redemptions make up the line"
    )
    treasury_ids: list[int] = Field(
        description="Tesouro purchases whose sales, coupons or maturity make up the line"
    )
    amount: Money


class VariableIncomeMonthOut(BaseModel):
    month: date
    calculated: bool = Field(description="False before the start of the calculation")
    comum_result: Money
    fii_result: Money
    comum_irrf: Money
    fii_irrf: Money
    comum_paid: Money | None = Field(description="None when no DARF was marked paid")
    fii_paid: Money | None
    comum_loss_before: Money
    fii_loss_before: Money


DeclarationWarningCode = Literal[
    "MISSING_CNPJ",
    "INCOME_MAYBE_MISSING",
    "LARGE_DIVIDENDS",
    "INCOME_TO_REVIEW",
    "BONUS_COST_MISSING",
    "BEFORE_START",
    "MONTHLY",
]


class DeclarationWarningOut(BaseModel):
    code: DeclarationWarningCode
    tickers: list[str] = []
    fixed_income_ids: list[int] = Field(
        default=[], description="MISSING_CNPJ: investments without the bank's CNPJ"
    )
    treasury_ids: list[int] = Field(
        default=[], description="MISSING_CNPJ: Tesouro purchases without the broker's CNPJ"
    )
    months: list[date] = []
    monthly_warning: TaxWarning | None = Field(
        default=None, description="MONTHLY: which of the monthly page's warnings"
    )


class DeclarationOut(BaseModel):
    year: int
    partial: bool = Field(description="True for the current year: values up to today")
    end: date = Field(description="31/12 of the year, or today for the current year")
    codes_year: int = Field(description="Year of the IRPF program the codes come from")
    assets: list[AssetItemOut]
    fixed_income: list[FixedIncomeItemOut]
    treasury: list[FixedIncomeItemOut] = Field(description="Tesouro Direto, at cost")
    isentos: list[IncomeLineOut]
    exclusiva: list[IncomeLineOut]
    variable_income: list[VariableIncomeMonthOut]
    warnings: list[DeclarationWarningOut]
