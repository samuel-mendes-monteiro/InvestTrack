# Tesouro Direto Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let users register Tesouro Direto purchases, valued daily by the Tesouro's own buy-back price, with custody, IOF, income tax, partial sales and coupons, everywhere fixed income already shows.

**Architecture:** A new pure module `core/treasury.py` (next to `core/fixed_income.py`, reusing its `ir_rate`/`iof_rate`) values purchases from a per-title daily price series. Prices come from Tesouro Transparente's CSV (`sources/tesouro.py`), stored in a new table and refreshed once a day by `MarketData` as one more benchmark-like period. Purchases live in their own tables and router (`/treasury`), and the portfolio, performance and declaration routes add Tesouro next to fixed income.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2 + Alembic, pytest; React + TypeScript + TanStack Query + openapi-fetch, vitest.

**Spec:** `docs/superpowers/specs/2026-12-12-tesouro-direto-design.md`

## Global Constraints

- Money is `Decimal` everywhere; a float raises `TypeError` in domain objects, as in `FixedIncome`.
- Layers import only downwards: `api -> storage -> sources -> core` (`tests/test_architecture.py`). `core` has no I/O.
- Code, comments, README and commits in English; UI copy in Portuguese.
- Price source URL: `https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv` — semicolon-separated, decimal comma, `dd/mm/yyyy`, columns `Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha`. ~15 MB, ~180k rows since 2004. A price of `0,00` means "no price".
- Custody: 0.20% a year on the value; Tesouro Selic exempt on the user's first R$ 10,000 of Tesouro Selic.
- IR and IOF: the existing `ir_rate` / `iof_rate` tables in `core/fixed_income.py`.
- Bens e Direitos for Tesouro: group `04`, code `02`. Its income goes to the same line as the CDB (`Line.FIXED_INCOME`).
- CDB/LCI/LCA behavior must not change: their existing tests stay green untouched.
- Non-goals (do not build): IGP-M+ titles (skipped by the parser), B3 import of Tesouro, Renda+/Educa+ payout phase, monthly DARF for Tesouro, anything that suggests which title to buy.

### Designer's calls (documented in `docs/calculation-rules.md` in Task 8)

- **Custody** accrues each calendar day `d` in `[start, day)` as `value(d) × 0.002 / 365`, where `value(d)` is quantity held × last known PU Venda ≤ `d`. For Selic, only the taxable share counts: `max(0, total_selic(d) − 10000) / total_selic(d)`, `total_selic` being the user's whole Tesouro Selic value that day. It is deducted from the net value and from the gain before IR. A sale takes its proportional share of the accrued custody. (B3 actually collects in January and July; the app tracks no cash, so the accrued amount is what matters.)
- **Coupons:** Prefixado com Juros Semestrais pays `1000 × (1.10^0.5 − 1)` per unit on 1 Jan and 1 Jul. IPCA+ com Juros Semestrais pays `VNA × (1.06^0.5 − 1)` per unit every 6 months on the 15th, in the maturity's month and 6 months off it (May/Nov or Feb/Aug). `VNA(15/M) = 1000 × ∏ (1 + IPCA_m/100)` for `m` from Jul/2000 to M−1; a month not yet published repeats the last one (estimate). IR on the whole coupon at `ir_rate(days since start)`; no IOF. (Simplification: the Tesouro deducts accrued interest bought with the title from the first coupon; the app doesn't.)
- **Coupons in the return:** a coupon is money out of the investment (like a partial redemption): a negative flow in `daily_series` and subtracted in `money_in`. The Proventos page lists them for display only; they are not `Income` objects.
- **Maturity:** a title still held at maturity is redeemed at the last PU Venda on or before the maturity date.
- **Value at maturity (secondary info):** only for Tesouro Prefixado (no coupons): `quantity held × 1000`. For other titles the field is `null` and the screen shows the contracted rate instead. (Narrower than the spec's "from the rate paid": projecting Selic/IPCA would be a guess.)
- **Contracted rate:** the purchase day's `Taxa Compra Manha` from the file, stored on the purchase when known; not typed.

## Review Focus

1. **Purchase dated today or on a weekend/holiday** (no price for that day yet): must value at the price paid, not show "—" forever or crash. → test in Task 2.
2. **Price download still running** (no rows for the title yet): the purchase's value is `None`, totals show unknown and `syncing` is true; never a partial total. → test in Task 6.
3. **Selling more units than held** (counting earlier sales) or a sale before the start/after maturity: 422, nothing stored. → tests in Tasks 2 and 5.
4. **A title that matured before today but has no price on the maturity date** (file stops a few days before): redeemed at the last price ≤ maturity, status `MATURED`. → test in Task 3.
5. **Deleting a wallet or the account with Tesouro in it:** purchases move to Geral / are deleted with their sales; the JSON export includes them. → tests in Task 5.

---

### Task 1: Parse the Tesouro price file

**Files:**
- Create: `investtrack/sources/tesouro.py`
- Modify: `investtrack/core/treasury.py` (create it with only `TitleKind` and `Title` for now)
- Test: `tests/test_tesouro_source.py`

**Interfaces:**
- Produces (core): `class TitleKind(StrEnum)`: `SELIC="SELIC"`, `PREFIXADO="PREFIXADO"`, `PREFIXADO_JS="PREFIXADO_JS"`, `IPCA="IPCA"`, `IPCA_JS="IPCA_JS"`, `RENDA="RENDA"`, `EDUCA="EDUCA"`. `@dataclass(frozen=True, order=True) class Title: kind: TitleKind; maturity: date` with `label` property → e.g. `"Tesouro IPCA+ 2035"`, `"Tesouro Prefixado com Juros Semestrais 2029"`, `"Tesouro Renda+ 2049"`, `"Tesouro Educa+ 2030"`, `"Tesouro Selic 2029"`.
- Produces (source): `@dataclass(frozen=True) class TreasuryPriceRow: title: Title; day: date; rate_buy: Decimal | None; rate_sell: Decimal | None; pu_buy: Decimal | None; pu_sell: Decimal | None`. `parse_treasury_csv(data: bytes) -> list[TreasuryPriceRow]`. `fetch_treasury_prices(session: requests.Session | None = None, timeout: float = 120.0) -> list[TreasuryPriceRow]`, raising the existing `HistoryUnavailableError` (from `sources/history.py`) on HTTP/network failure.
- CSV name → kind: `"Tesouro Selic"`, `"Tesouro Prefixado"`, `"Tesouro Prefixado com Juros Semestrais"`, `"Tesouro IPCA+"`, `"Tesouro IPCA+ com Juros Semestrais"`, `"Tesouro Renda+ Aposentadoria Extra"`, `"Tesouro Educa+"`. Anything else (IGPM+) is skipped.

- [ ] **Step 1: Write the failing tests**

```python
SAMPLE = (
    "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"
    "Tesouro Selic;01/03/2029;11/12/2026;0,05;0,06;20476,77;20461,75;20461,75\n"
    "Tesouro IPCA+ com Juros Semestrais;15/05/2035;11/12/2026;7,44;7,56;4412,06;4376,93;4376,93\n"
    "Tesouro Prefixado com Juros Semestrais;01/01/2023;29/12/2022;14,08;14,20;0,00;1047,70;1047,70\n"
    "Tesouro IGPM+ com Juros Semestrais;01/01/2031;11/12/2026;7,61;7,73;8247,14;8207,97;8207,97\n"
).encode()


def test_parses_rows_with_decimal_comma_and_br_dates():
    rows = parse_treasury_csv(SAMPLE)
    selic = rows[0]
    assert selic.title == Title(TitleKind.SELIC, date(2029, 3, 1))
    assert selic.day == date(2026, 12, 11)
    assert selic.pu_sell == Decimal("20461.75")
    assert selic.rate_buy == Decimal("0.05")
    assert rows[1].title.kind is TitleKind.IPCA_JS


def test_zero_price_means_no_price():
    assert parse_treasury_csv(SAMPLE)[2].pu_buy is None
    assert parse_treasury_csv(SAMPLE)[2].pu_sell == Decimal("1047.70")


def test_igpm_titles_are_skipped():
    assert len(parse_treasury_csv(SAMPLE)) == 3


def test_label():
    assert Title(TitleKind.IPCA, date(2035, 5, 15)).label == "Tesouro IPCA+ 2035"


def test_fetch_failure_raises_history_unavailable():
    # requests session stub whose get() raises requests.ConnectionError
    with pytest.raises(HistoryUnavailableError):
        fetch_treasury_prices(session=FailingSession())
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_tesouro_source.py -v` — Expected: FAIL (module not found).
- [ ] **Step 3: Implement** `TitleKind`, `Title` in `core/treasury.py` (module docstring stub: "Pure Tesouro Direto calculations"), and the parser/fetcher in `sources/tesouro.py`. Decode as `latin-1` (the file is ASCII today; latin-1 never fails). Use `csv.reader(..., delimiter=";")`.
- [ ] **Step 4: Run** `.venv/bin/pytest tests/test_tesouro_source.py tests/test_architecture.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git add investtrack/core/treasury.py investtrack/sources/tesouro.py tests/test_tesouro_source.py && git commit -m "Parse the Tesouro Direto price file"`

---

### Task 2: Value a purchase: price, custody, taxes, sales

**Files:**
- Modify: `investtrack/core/treasury.py`
- Test: `tests/test_treasury.py`

**Interfaces:**
- Consumes: `Title`, `TitleKind` (Task 1); `ir_rate`, `iof_rate`, `ONE`, `ZERO` from `core/fixed_income.py` / `core/portfolio.py`.
- Produces:
  - `CUSTODY_RATE = Decimal("0.002")`, `SELIC_CUSTODY_EXEMPT = Decimal("10000")`.
  - `@dataclass(frozen=True) class Sale: day: date; quantity: Decimal; unit_price: Decimal` (positive Decimals, else `ValueError`/`TypeError`).
  - `@dataclass(frozen=True) class Treasury: title: Title; start: date; quantity: Decimal; unit_price: Decimal; sales: tuple[Sale, ...] = ()` — validates: Decimals, quantity > 0 and a multiple of `0.01`, unit_price > 0, `start < title.maturity`, each sale `start < day <= title.maturity`, cumulative sold never exceeds quantity (`SaleTooLargeError(day, requested, available)`, a `ValueError`); sales sorted by day. Properties: `held_on(day) -> Decimal` (quantity minus sales with `sale.day <= day`), `sold_out_on -> date | None` (day the held quantity reaches 0).
  - `class Prices`: built as `Prices(by_title: dict[Title, dict[date, Decimal]], ipca: dict[date, Decimal] | None = None)`; `price_on(title, day) -> Decimal | None` = last PU Venda on or before `day`; `last_day -> date | None` = newest day in any series.
  - `@dataclass(frozen=True) class TreasuryValuation: day: date; quantity: Decimal; gross: Decimal; principal: Decimal; custody: Decimal; iof: Decimal; ir: Decimal` with `net = gross − custody − iof − ir` and `gross_return` (%, `(gross / principal − 1) × 100`).
  - `valuations(investments: Mapping[int, Treasury], prices: Prices, day: date) -> dict[int, TreasuryValuation | None]` — all at once, because the Selic exemption depends on the user's total Selic. `None` = no price known yet for that title on or before `day` **and** the purchase isn't newer than `prices.last_day`.
  - `sale_valuations(investments: Mapping[int, Treasury], prices: Prices) -> dict[int, list[TreasuryValuation]]` — taxes on each sale, in `investment.sales` order, gross = `sale.quantity × sale.unit_price`, principal = `sale.quantity × unit_price`, custody = the sale's share of custody accrued until its day.

- [ ] **Step 1: Write the failing tests** (`P = Title(TitleKind.PREFIXADO, date(2031, 1, 1))`, `S = Title(TitleKind.SELIC, date(2029, 3, 1))`)

```python
def test_value_is_quantity_times_buy_back_price_with_custody_and_ir():
    inv = Treasury(P, date(2026, 1, 2), Decimal("2"), Decimal("800"))
    prices = Prices({P: {date(2026, 1, 2): Decimal("800"), date(2026, 7, 1): Decimal("850")}})
    v = valuations({1: inv}, prices, date(2026, 7, 1))[1]
    assert v.gross == Decimal("1700")
    assert v.principal == Decimal("1600")
    assert round(v.custody, 2) == Decimal("1.58")  # 1600 x 0.2% x 180/365
    assert v.iof == 0
    assert round(v.ir, 2) == Decimal("22.14")  # (100 - custody) x 22.5%
    assert round(v.net, 2) == Decimal("1676.28")


def test_selic_custody_only_above_ten_thousand():
    one_year = {date(2025, 1, 2): Decimal("10000"), date(2026, 1, 2): Decimal("10000")}
    big = Treasury(S, date(2025, 1, 2), Decimal("2"), Decimal("10000"))  # 20 000
    v = valuations({1: big}, Prices({S: one_year}), date(2026, 1, 2))[1]
    assert round(v.custody, 2) == Decimal("20.00")  # half of 20 000 x 0.2% x 365/365
    small = {
        1: Treasury(S, date(2025, 1, 2), Decimal("0.5"), Decimal("10000")),
        2: Treasury(S, date(2025, 1, 2), Decimal("0.3"), Decimal("10000")),
    }
    assert all(
        v.custody == 0 for v in valuations(small, Prices({S: one_year}), date(2026, 1, 2)).values()
    )


def test_iof_within_30_days():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    v = valuations({1: inv}, Prices({P: {date(2026, 1, 12): Decimal("810")}}), date(2026, 1, 12))[1]
    assert v.iof > 0


def test_purchase_after_last_price_is_worth_what_was_paid():  # Review Focus 1
    inv = Treasury(P, date(2026, 12, 12), Decimal("1"), Decimal("583"))
    v = valuations({1: inv}, Prices({P: {date(2026, 12, 11): Decimal("583")}}), date(2026, 12, 12))[
        1
    ]
    assert v.gross == Decimal("583") and v.ir == 0 and v.custody == 0


def test_no_price_at_all_is_unknown():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    assert valuations({1: inv}, Prices({}), date(2026, 7, 1))[1] is None


def test_partial_sale_takes_its_principal_and_leaves_the_rest():
    inv = Treasury(
        P,
        date(2026, 1, 2),
        Decimal("4"),
        Decimal("100"),
        (Sale(date(2026, 3, 3), Decimal("1"), Decimal("110")),),
    )
    prices = Prices({P: {date(2026, 1, 2): Decimal("100"), date(2026, 3, 3): Decimal("110")}})
    after = valuations({1: inv}, prices, date(2026, 3, 3))[1]
    assert after.quantity == Decimal("3") and after.principal == Decimal("300")
    sold = sale_valuations({1: inv}, prices)[1][0]
    assert sold.gross == Decimal("110") and sold.principal == Decimal("100")


def test_selling_more_than_held_is_refused():  # Review Focus 3
    with pytest.raises(SaleTooLargeError):
        Treasury(
            P,
            date(2026, 1, 2),
            Decimal("2"),
            Decimal("800"),
            (
                Sale(date(2026, 2, 2), Decimal("1.5"), Decimal("800")),
                Sale(date(2026, 3, 2), Decimal("1"), Decimal("800")),
            ),
        )


def test_sale_before_start_or_after_maturity_is_refused():
    with pytest.raises(ValueError):
        Treasury(
            P,
            date(2026, 1, 2),
            Decimal("1"),
            Decimal("800"),
            (Sale(date(2026, 1, 1), Decimal("1"), Decimal("800")),),
        )


def test_quantity_must_be_in_hundredths():
    with pytest.raises(ValueError):
        Treasury(P, date(2026, 1, 2), Decimal("0.005"), Decimal("800"))


def test_float_is_refused():
    with pytest.raises(TypeError):
        Treasury(P, date(2026, 1, 2), 1.0, Decimal("800"))
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_treasury.py -v` — Expected: FAIL (names not defined).
- [ ] **Step 3: Implement** the interfaces above in `core/treasury.py`. Taxes: `gain = max(gross − principal − custody, 0)`, `iof = gain × iof_rate(days)`, `ir = (gain − iof) × ir_rate(days)`, `days = (day − start).days`. Expand the module docstring with the rules (custody, exemption, sales), like `fixed_income.py`'s.
- [ ] **Step 4: Run** `.venv/bin/pytest tests/test_treasury.py tests/test_fixed_income.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Value Tesouro purchases with custody, IOF and income tax"` (add the two files).

---

### Task 3: Coupons, maturity, and the series for the return

**Files:**
- Modify: `investtrack/core/treasury.py`
- Test: `tests/test_treasury.py`

**Interfaces:**
- Consumes: Task 2's `Treasury`, `Prices` (with `ipca`), `valuations`.
- Produces:
  - `@dataclass(frozen=True) class Coupon: key: int; day: date; quantity: Decimal; gross: Decimal; ir: Decimal; estimated: bool` with `net = gross − ir`.
  - `coupon_dates(title: Title) -> list[date]` (empty for kinds without coupons).
  - `vna(day: date, ipca: dict[date, Decimal]) -> tuple[Decimal, bool]` → (value, estimated).
  - `coupons(investments: Mapping[int, Treasury], prices: Prices, until: date) -> list[Coupon]` — paid dates `> start` and `<= min(until, maturity)` for the quantity held the day before; sorted by day then key.
  - `status(investment: Treasury, prices: Prices) -> Literal["ACTIVE", "SOLD", "MATURED"]` — SOLD when `sold_out_on` is set; MATURED when `prices.last_day >= maturity`.
  - `maturity_value(investment: Treasury, day: date) -> Decimal | None` — Prefixado only: `held_on(day) × 1000`.
  - `daily_series(investments: Mapping[int, Treasury], prices: Prices, days: list[date]) -> tuple[dict[date, Decimal], dict[date, Decimal]]` — same contract as `fixed_income.daily_series`: purchase = +flow on its first day (`quantity × unit_price`), sales and coupons = −flow (gross) on their day, maturity = −flow of the whole gross on the maturity's last day; values are gross after that day's flows.
  - `daily_net_values(investments, prices, days) -> dict[date, Decimal]` — net (after custody, IOF, IR) on the same days.
  - `money_in(investments, prices, today: date) -> Decimal | None` — purchases − sales (gross) − coupons (gross) − maturity payout; `None` if a maturity payout is unknown.

- [ ] **Step 1: Write the failing tests**

```python
NTNF = Title(TitleKind.PREFIXADO_JS, date(2029, 1, 1))
NTNB = Title(TitleKind.IPCA_JS, date(2035, 5, 15))


def test_prefixado_coupon_every_january_and_july():
    inv = Treasury(NTNF, date(2026, 1, 2), Decimal("3"), Decimal("930"))
    [c] = coupons({1: inv}, Prices({NTNF: {date(2026, 1, 2): Decimal("930")}}), date(2026, 7, 1))
    assert c.day == date(2026, 7, 1)
    assert round(c.gross, 2) == Decimal("146.43")  # 3 x 1000 x (1.10^0.5 - 1)
    assert round(c.ir, 2) == Decimal("32.95")  # 180 days: 22.5%


def test_ipca_coupon_uses_vna_and_maturity_month():
    ipca = {date(y, m, 1): Decimal("0") for y in range(2000, 2027) for m in range(1, 13)}
    inv = Treasury(NTNB, date(2026, 1, 2), Decimal("2"), Decimal("4400"))
    [c] = coupons(
        {1: inv}, Prices({NTNB: {date(2026, 1, 2): Decimal("4400")}}, ipca), date(2026, 6, 1)
    )
    assert c.day == date(2026, 5, 15)
    assert round(c.gross, 2) == Decimal("59.13")  # 2 x 1000 x (1.06^0.5 - 1)
    assert c.estimated is False


def test_vna_repeats_last_ipca_when_month_missing():
    value, estimated = vna(
        date(2026, 5, 15),
        {date(2026, 2, 1): Decimal("0.5")}
        | {date(y, m, 1): Decimal("0") for y in range(2000, 2026) for m in range(1, 13)},
    )
    assert estimated is True


def test_coupon_only_for_units_still_held():
    inv = Treasury(
        NTNF,
        date(2026, 1, 2),
        Decimal("3"),
        Decimal("930"),
        (Sale(date(2026, 3, 2), Decimal("2"), Decimal("940")),),
    )
    [c] = coupons({1: inv}, Prices({NTNF: {date(2026, 1, 2): Decimal("930")}}), date(2026, 7, 1))
    assert c.quantity == Decimal("1")


def test_matured_without_price_on_maturity_uses_last_price():  # Review Focus 4
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"))
    prices = Prices({t: {date(2025, 6, 2): Decimal("930"), date(2025, 12, 30): Decimal("999.80")}})
    assert (
        status(inv, Prices({t: prices.by_title[t], P: {date(2026, 1, 5): Decimal("1")}}))
        == "MATURED"
    )
    values, flows = daily_series({1: inv}, prices, [date(2025, 6, 2), date(2025, 12, 30)])
    assert flows[date(2025, 12, 30)] == Decimal("-999.80")


def test_series_flows_match_money_in():
    inv = Treasury(NTNF, date(2026, 1, 2), Decimal("3"), Decimal("930"))
    days = [date(2026, 1, 2), date(2026, 7, 1)]
    prices = Prices({NTNF: {d: Decimal("930") for d in days}})
    values, flows = daily_series({1: inv}, prices, days)
    assert flows[date(2026, 1, 2)] == Decimal("2790")
    assert round(flows[date(2026, 7, 1)], 2) == Decimal("-146.43")
    assert round(money_in({1: inv}, prices, date(2026, 7, 1)), 2) == round(
        Decimal("2790") - Decimal("146.4265"), 2
    )


def test_maturity_value_only_for_prefixado():
    assert maturity_value(
        Treasury(P, date(2026, 1, 2), Decimal("2"), Decimal("800")), date(2026, 7, 1)
    ) == Decimal("2000")
    assert (
        maturity_value(
            Treasury(NTNF, date(2026, 1, 2), Decimal("2"), Decimal("900")), date(2026, 7, 1)
        )
        is None
    )
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_treasury.py -v` — Expected: new tests FAIL.
- [ ] **Step 3: Implement.** IPCA_JS coupon dates: the 15th of the maturity's month and of the month 6 months off it, every year. PREFIXADO_JS: 1 Jan and 1 Jul. A sale or maturity on a coupon date: the coupon is paid first (quantity held the day before).
- [ ] **Step 4: Run** `.venv/bin/pytest tests/test_treasury.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Add Tesouro coupons, maturity and daily series"`.

---

### Task 4: Store prices and keep them fresh

**Files:**
- Modify: `investtrack/storage/models.py`, `investtrack/storage/market_data.py`
- Create: `investtrack/storage/migrations/versions/0009_treasury.py`
- Test: `tests/test_market_data.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces (models):
  - `TreasuryPrice` (`treasury_prices`): `kind` (String 15), `maturity` (Date), `date` (Date), `rate_buy`, `rate_sell`, `pu_buy`, `pu_sell` (`SafeDecimal`, nullable); primary key `(kind, maturity, date)`.
  - `TreasuryRecord` (`treasury`): `id`, `user_id` (`owner_column()`), `wallet_id` (`wallet_column()`), `kind`, `maturity`, `start`, `quantity`, `unit_price`, `rate` (nullable, the purchase day's Taxa Compra), `broker_cnpj` (String 14, nullable); relationship `sales` → `TreasurySaleRecord` (cascade delete-orphan, `lazy="selectin"`, ordered by date, id).
  - `TreasurySaleRecord` (`treasury_sales`): `id`, `treasury_id` (FK `treasury.id` ondelete CASCADE, indexed), `date`, `quantity`, `unit_price`.
- Produces (market data): `TESOURO = "TESOURO"` period, in `_missing_benchmarks` (missing when not loaded today), loaded via an injected `fetch_treasury: Callable[[], list[TreasuryPriceRow]] = fetch_treasury_prices`. Saving inserts only rows newer than the newest stored `date` (first load inserts all, in chunks of 5 000). New methods on `MarketData`, `StaticMarketData` (constructor arg `treasury: dict[Title, dict[date, TreasuryPriceRow]] | None`) and the `MarketDataSource` protocol:
  - `treasury_prices(titles: set[Title], start: date) -> dict[Title, dict[date, Decimal]]` (PU Venda, `None` rows left out)
  - `treasury_quote(title: Title, day: date) -> TreasuryPriceRow | None` (last row on or before `day`; for the form's pre-fill and rate)
  - `treasury_titles(day: date) -> list[Title]` (titles with a PU Compra on the newest day ≤ `day`)

- [ ] **Step 1: Write the failing tests** in `tests/test_market_data.py`, following the existing fake-fetcher style:
  - `test_treasury_prices_are_loaded_once_a_day` — the fake fetcher is called once on the first sync and not again the same day; `treasury_prices({S}, date(2026,1,1))` returns the stored PU Venda.
  - `test_treasury_reload_inserts_only_new_days` — the second day's fetch returns old + new rows; the table holds each `(kind, maturity, date)` once.
  - `test_treasury_failure_does_not_stop_other_downloads` — fetcher raises `HistoryUnavailableError`; CDI is still saved.
  - `test_treasury_titles_on_a_day` and `test_treasury_quote_uses_last_day_before`.
  - In `tests/test_migrations.py`, the existing upgrade/downgrade round-trip covers 0009 (add the new tables to whatever it asserts).
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_market_data.py tests/test_migrations.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** models, migration `0009_treasury` (down_revision `0008_wallets`'s id), and the market data changes. Update the `market_data.py` docstring ("Ibovespa, CDI, IPCA and Tesouro prices are refreshed once a day").
- [ ] **Step 4: Run** `.venv/bin/pytest -q` — Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -m "Store Tesouro prices and refresh them daily"`.

---

### Task 5: Tesouro API

**Files:**
- Modify: `investtrack/storage/repository.py`, `investtrack/storage/wallets.py`, `investtrack/storage/auth.py`, `investtrack/api/schemas.py`, `investtrack/api/views.py`, `investtrack/api/errors.py`, `investtrack/api/app.py`, `investtrack/api/routes/auth.py`
- Create: `investtrack/api/routes/treasury.py`
- Test: `tests/test_api_treasury.py`

**Interfaces:**
- Consumes: Tasks 2–4.
- Produces (repository): `treasury_to_domain(record) -> Treasury`, `list_treasury(session, user_id, *, wallet_id=None) -> list[TreasuryRecord]`, `add_treasury(session, user_id, investment, rate, *, bucket) -> TreasuryRecord`, `get_treasury(...)` (raises `TreasuryNotFoundError`), `update_treasury(session, user_id, id, edited: Treasury) -> TreasuryRecord` (keeps sales; domain validation raises if they no longer fit), `add_treasury_sale(session, user_id, id, sale: Sale)`, `delete_treasury_sale(session, user_id, id, sale_id)` (`TreasurySaleNotFoundError`), `move_treasury(session, user_id, id, wallet_id)`, `delete_treasury(session, user_id, id)`, `set_broker_cnpj(...)`.
- Produces (views): `treasury_prices_for(market, records) -> Prices`, `treasury_out(record, investment, valuation, sales, coupons, prices) -> TreasuryOut`, `list_treasury(session, user_id, market, background, *, wallet_id=None) -> list[TreasuryOut]` (starts `sync_market_data` like `list_fixed_income`).
- Produces (schemas): `TreasuryCreate {kind, maturity, start: PastDate-or-today, quantity, unit_price, wallet_id}`; `TreasurySaleIn {date, quantity, unit_price}`; `TreasurySaleOut {id, date, quantity, unit_price, gross, custody, iof, ir, net}` (taxes `None` while unknown); `CouponOut {date, quantity, gross, ir, net, estimated}`; `TreasuryOut {id, kind, maturity, label, start, quantity, unit_price, rate, held, status, as_of, gross, custody, iof, ir, net, gross_return, maturity_value, sales, coupons, broker_cnpj, wallet_id}`; `TreasuryTitleOut {kind, maturity, label, pu_buy, rate_buy}`.
- Routes (`prefix="/treasury"`, tag `"tesouro"`): `GET ""`, `POST ""` (201), `PUT "/{id}"`, `DELETE "/{id}"` (204), `POST "/{id}/sales"` (201), `DELETE "/{id}/sales/{sale_id}"`, `PUT "/{id}/cnpj"`, `PUT "/{id}/wallet"`, `GET "/titles?day=YYYY-MM-DD"` → `list[TreasuryTitleOut]` (titles on sale that day, with PU Compra and Taxa Compra for the pre-fill). Error codes: `TREASURY_NOT_FOUND` (404), `INVALID_TREASURY` (422), `SALE_TOO_LARGE` (422), `TREASURY_SALE_NOT_FOUND` (404).
- Wallet deletion moves `TreasuryRecord` to Geral; account deletion deletes treasury rows and their sales; the JSON export (`routes/auth.py`) adds a `"treasury"` list with sales.

- [ ] **Step 1: Write the failing tests** with a `StaticMarketData` holding prices for one Prefixado and one Selic:
  - `test_create_treasury_and_value_it` — POST returns 201, `status == "ACTIVE"`, `gross == quantity × last PU Venda`, `label == "Tesouro Prefixado 2031"`, `rate` = the file's Taxa Compra of the start day.
  - `test_titles_for_the_form` — `GET /treasury/titles?day=...` lists the titles with `pu_buy`.
  - `test_sell_part_then_too_much` — first sale 201 and `held` drops; a second sale over what is left → 422 `SALE_TOO_LARGE`, nothing stored (Review Focus 3).
  - `test_edit_keeps_sales_and_refuses_if_they_no_longer_fit`.
  - `test_other_users_treasury_is_404`.
  - `test_wallet_filter_and_move`.
  - `test_deleting_wallet_moves_treasury_to_geral` and `test_deleting_account_deletes_treasury`, `test_export_includes_treasury` (Review Focus 5).
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_api_treasury.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** following `routes/fixed_income.py` (thin routes, errors via `api_error`). Register the router in `app.py`.
- [ ] **Step 4: Run** `.venv/bin/pytest -q` — Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -m "Add the Tesouro Direto API"`.

---

### Task 6: Tesouro in the portfolio, return and declaration

**Files:**
- Modify: `investtrack/api/views.py` (`current_value`), `investtrack/api/routes/portfolio.py`, `investtrack/api/routes/performance.py`, `investtrack/api/routes/declaration.py`, `investtrack/api/schemas.py` (`PortfolioTotals.treasury`), `investtrack/core/irpf.py`, `investtrack/core/fixed_income.py` (`Product.TESOURO`)
- Test: `tests/test_api_treasury.py`, `tests/test_irpf.py`

**Interfaces:**
- Consumes: Tasks 3 and 5.
- Produces:
  - `Product.TESOURO = "TESOURO"`; `FixedIncome.__post_init__` rejects it (`ValueError("use the Tesouro screen")`); `FIXED_INCOME_CODES[Product.TESOURO] = ("04", "02")`.
  - `irpf.treasury_items(investments: Mapping[int, Treasury], year, end, prices) -> list[FixedIncomeItem]` — value is **cost** (quantity held × unit price) on 31/12 of the previous year and on `end`, `product=Product.TESOURO`, keys offset so they never collide with fixed income keys: key = `-id`.
  - `irpf.treasury_redemptions(investments, year, end, prices) -> list[Redemption]` — sales, maturities and coupons of `year` up to `end`, `product=Product.TESOURO` (coupon: principal 0), key `-id`. Passed to `income_lines` together with the fixed income redemptions; `bank_of` gets `-id → broker_cnpj`.
  - `PortfolioTotals.treasury: Money | None` (net of the active titles, `None` while unknown) and `current_value` adds it.

- [ ] **Step 1: Write the failing tests**
  - `test_portfolio_totals_include_treasury` — `/portfolio` → `totals.treasury` equals the sum of the active titles' `net`.
  - `test_unknown_treasury_value_makes_total_unknown` — StaticMarketData without prices for the title → `totals.treasury is None` and `syncing is True` (Review Focus 2).
  - `test_performance_counts_treasury_flows` — a single Prefixado bought on day 1 at 100 and worth 110 on day 2 → TWR 10%; `invested` includes it.
  - `test_irpf_treasury_items_at_cost` and `test_irpf_treasury_income_on_fixed_income_line` (sale gain and coupon net in `Line.FIXED_INCOME`), in `tests/test_irpf.py`.
  - `test_declaration_lists_treasury` (API).
- [ ] **Step 2: Run** the new tests — Expected: FAIL.
- [ ] **Step 3: Implement.** In `performance.py` add Tesouro's `daily_series` values/flows and `daily_net_values` to the fixed income ones (sum dicts by day) and its `money_in` to `invested_now`; `start` also considers Tesouro purchases. Bens e Direitos at cost matches how the declaration already reports shares (not market value).
- [ ] **Step 4: Run** `.venv/bin/pytest -q` — Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -m "Count Tesouro in the portfolio, return and declaration"`.

---

### Task 7: Screens

**Files:**
- Modify: `web/src/api/schema.d.ts` (regenerated), `web/src/api/queries.ts`, `web/src/labels.ts`, `web/src/operations/NewOperationDialog.tsx`, `web/src/portfolio/PortfolioPage.tsx`, `web/src/income/IncomePage.tsx`, `web/src/tax/DeclarationTab.tsx`
- Create: `web/src/treasury/TreasuryCard.tsx`, `web/src/treasury/TreasuryForm.tsx`, `web/src/treasury/TreasuryDialog.tsx` (sales + coupons of one title), `web/src/treasury/TreasuryCard.test.tsx`

**Interfaces:**
- Consumes: Task 5 routes.
- Produces (queries): `useTreasury(all?: boolean)`, `useTreasuryTitles(day: string)`, `useCreateTreasury`, `useUpdateTreasury`, `useDeleteTreasury`, `useAddTreasurySale`, `useDeleteTreasurySale`, `useMoveTreasury`, `useSetBrokerCnpj`; all invalidate `['treasury']`, `['portfolio']`, `['performance']` as the fixed income mutations do.

- [ ] **Step 1: Regenerate types:** `npm --prefix web run gen:api` — Expected: `schema.d.ts` gains `/api/treasury`.
- [ ] **Step 2: Write the failing tests** in `TreasuryCard.test.tsx` (same mocking style as `FixedIncomeCard.test.tsx`):
  - renders a row with `Tesouro Prefixado 2031`, quantity, bruto, líquido;
  - totals show "—" when any active `net` is null, with the notice "Aguardando os preços do Tesouro…";
  - the form pre-fills `Preço unitário` from `/treasury/titles` for the chosen day and title;
  - selling more than held shows the API's error message.
- [ ] **Step 3: Run** `npm --prefix web test -- TreasuryCard` — Expected: FAIL.
- [ ] **Step 4: Implement.** `NewOperationDialog` gets a third choice "Tesouro Direto" next to the existing ones. `TreasuryCard` sits under the Renda fixa card on the Carteira: columns Título, Taxa (`IPCA + 7,44% a.a.`, `13,65% a.a.`, `Selic + 0,05%`), Qtd., Aplicado, Bruto, Custódia, Líquido, Rent. bruta, actions Vender…/Editar/Apagar. Footnote: buy-back price of the last day published by the Tesouro; custody 0,20% a.a. (Selic exempt up to R$ 10 mil); IR and IOF as in the CDB. `TreasuryDialog` lists sales and coupons; "Valor no vencimento" when `maturity_value` is not null. The Proventos page adds a "Cupons do Tesouro" table (date, título, bruto, IR, líquido) when there are any. The declaration tab shows Tesouro items/lines (product label `Tesouro Direto`) and asks for the broker's CNPJ like it does the bank's.
- [ ] **Step 5: Run** `npm --prefix web test && npm --prefix web run build` — Expected: PASS, no type errors.
- [ ] **Step 6: Verify in the browser** with `preview_start {name: "web"}` against the local API: add a Tesouro IPCA+ purchase, see it on the Carteira and in Patrimônio; sell part; screenshot.
- [ ] **Step 7: Commit** `git commit -m "Add Tesouro Direto to the screens"`.

---

### Task 8: Demo account and docs

**Files:**
- Modify: `investtrack/storage/demo.py`, `README.md`, `docs/calculation-rules.md`, `docs/api.md`
- Test: existing demo test (if any) / `tests/test_repository.py`

- [ ] **Step 1:** Add one Tesouro IPCA+ 2035 purchase to the demo (in a wallet if the demo has wallets); run `.venv/bin/pytest -q` — Expected: PASS.
- [ ] **Step 2:** `docs/calculation-rules.md`: a "Tesouro Direto" section with the value rule, custody and Selic exemption, coupons and their simplification, maturity, and the IRPF codes. README: feature list, module table (`core/treasury.py`, `sources/tesouro.py`), roadmap line. `docs/api.md`: the `/treasury` routes.
- [ ] **Step 3: Run** `.venv/bin/pytest -q && npm --prefix web test` — Expected: PASS.
- [ ] **Step 4: Commit** `git commit -m "Document Tesouro Direto and add it to the demo"`.
