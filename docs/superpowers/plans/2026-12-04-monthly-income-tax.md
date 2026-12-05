# Monthly Income Tax (IR) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **This project is a learning project:** Claude writes the code and explains the non-obvious decisions (finance rules, architecture, tests), never language basics. Each task starts with a **Why** line to explain when the task is done.

**Goal:** A page "Imposto de Renda" that shows, per month, the income tax owed on swing-trade sales on B3, the DARF and its due date, with paid marks.

**Architecture:** The calculation core produces the list of realized sales from the same loop that computes positions; a new pure module `core/tax.py` turns those sales into months. Storage keeps only what the user enters (opening losses, paid marks, type corrections). A FastAPI router serves the months; a React page shows them.

**Tech Stack:** Python 3.12+, Decimal, SQLAlchemy + Alembic, FastAPI, pytest; React + TypeScript, TanStack Query, openapi-fetch, vitest.

**Spec:** `docs/superpowers/specs/2026-12-04-monthly-income-tax-design.md`

## Global Constraints

- Money is always `Decimal`, never float; no rounding in the core (rounded only for display, `Money` in schemas).
- Layers import only downwards: api → storage → sources → core (`tests/test_architecture.py`). `core/tax.py` and `core/calendar.py` import nothing from storage/api.
- No calculated tax is stored. Only `tax_settings`, `darf_payments`, `asset_type_overrides`.
- Rates: Comum 15% (`Decimal("0.15")`), FII 20% (`Decimal("0.20")`). Stock exemption: STOCK sales ≤ `Decimal("20000")` in the month. IRRF `Decimal("0.00005")` of sale value; a day's IRRF ≤ `Decimal("1.00")` is zero. DARF minimum `Decimal("10")`. DARF code `6015`.
- Day trade is not supported; never add a broker field.
- UI copy in Portuguese, exact warning texts as in Task 6.
- After any API change: `npm --prefix web run gen:api` and commit `web/openapi.json` + `web/src/api/schema.d.ts`.
- Tests: `.venv/bin/pytest` and `npm --prefix web test`; lint `.venv/bin/ruff check .`.

## Review Focus

- **A user with no sales at all** opens /imposto: empty year, no error, no division by zero. → test in Task 5.
- **Editing an old trade after a DARF was marked paid**: the page shows "pago R$ X, recalculado R$ Y" and later months use the recalculated amount. → tests in Tasks 3 and 5.
- **A sale whose ticker had a split/bonus before it**: cost uses the adjusted average price. → test in Task 1.
- **Opening start month after some sales**: those earlier sales don't appear and their losses don't double-count. → test in Task 3.
- **A month's DARF carried below R$ 10 into January of the next year** keeps carrying (only IRRF resets at the year boundary). → test in Task 3.

---

### Task 1: Realized sales from the core

**Why:** the tax needs every sale with its cost at the average price of that moment. Producing them in the same loop as `calculate_position` guarantees the Carteira and the tax never disagree (the spec's anti-goal).

**Files:**
- Modify: `investtrack/core/portfolio.py`
- Test: `tests/test_portfolio.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class RealizedSale:
      ticker: str
      date: date
      quantity: Decimal
      sale_value: Decimal   # quantity × price
      cost: Decimal         # quantity × average price at the moment of sale
      fees: Decimal
      @property
      def result(self) -> Decimal: ...  # sale_value − cost − fees

  def realized_sales(operations: list[Operation], stock_events: Iterable[StockEvent] = ()) -> list[RealizedSale]
  ```
  sorted by (date, ticker), stable.

- [ ] **Step 1: Write the failing tests**

```python
def test_realized_sale_has_cost_at_average_price():
    [s] = realized_sales([buy(1, "100", "30"), buy(2, "100", "40"), sell(3, "50", "50", fees="5")])
    assert (s.quantity, s.sale_value, s.cost, s.fees, s.result) == (
        Decimal("50"),
        Decimal("2500"),
        Decimal("1750"),
        Decimal("5"),
        Decimal("745"),
    )


def test_realized_sales_add_up_to_realized_profit():
    ops = [
        buy(1, "100", "30"),
        sell(2, "40", "35", fees="2"),
        buy(3, "10", "20"),
        sell(4, "70", "25"),
    ]
    assert sum(s.result for s in realized_sales(ops)) == calculate_position(ops).realized_profit


def test_realized_sale_after_split_uses_adjusted_cost():
    split = StockEvent("PETR4", StockEventType.SPLIT, date(2026, 1, 2), Decimal("2"))
    [s] = realized_sales([buy(1, "100", "30"), sell(3, "100", "20")], [split])
    assert (s.cost, s.result) == (Decimal("1500"), Decimal("500"))


def test_realized_sales_of_several_tickers_are_in_date_order():
    ops = [
        buy(1, "10", "10", ticker="VALE3"),
        buy(1, "10", "10"),
        sell(5, "10", "11"),
        sell(3, "10", "12", ticker="VALE3"),
    ]
    assert [(s.ticker, s.date.day) for s in realized_sales(ops)] == [("VALE3", 3), ("PETR4", 5)]
```

- [ ] **Step 2: Run them, expect FAIL** — `.venv/bin/pytest tests/test_portfolio.py -k realized_sale -v` → ImportError `realized_sales`.

- [ ] **Step 3: Implement.** Move the body of `calculate_position` into a private `_replay(operations, stock_events) -> tuple[Position, list[RealizedSale]]` that appends a `RealizedSale` in the SELL branch (before `quantity` and `avg_price` change). `calculate_position` returns `_replay(...)[0]` with the same signature and docstring. `realized_sales` groups by ticker like `calculate_portfolio` and concatenates `_replay(...)[1]`, then sorts.

- [ ] **Step 4: Run the whole suite** — `.venv/bin/pytest` → all PASS (no existing test changes).

- [ ] **Step 5: Commit** — `git commit -m "Return each sale with its cost from the position calculation"`

---

### Task 2: Business days and DARF due date

**Why:** the DARF is due on the last business day of the following month, and the project only knows past business days (from the CDI series). Holidays that depend on Easter must be computed, not listed per year.

**Files:**
- Create: `investtrack/core/calendar.py`
- Test: `tests/test_calendar.py`

**Interfaces:**
- Produces: `is_business_day(day: date) -> bool`, `darf_due_date(month: date) -> date` (`month` = first day of the month the tax refers to).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(
    "day",
    [
        "2026-01-01",
        "2026-02-16",
        "2026-02-17",
        "2026-04-03",
        "2026-04-21",
        "2026-05-01",
        "2026-06-04",
        "2026-09-07",
        "2026-10-12",
        "2026-11-02",
        "2026-11-15",
        "2026-11-20",
        "2026-12-25",
    ],
)
def test_national_bank_holidays_are_not_business_days(day):
    assert not is_business_day(date.fromisoformat(day))


def test_weekend_is_not_a_business_day():
    assert not is_business_day(date(2026, 2, 28)) and is_business_day(date(2026, 2, 27))


@pytest.mark.parametrize(
    "month, due",
    [("2026-01-01", "2026-02-27"), ("2026-02-01", "2026-03-31"), ("2026-12-01", "2027-01-29")],
)
def test_darf_is_due_on_the_last_business_day_of_the_next_month(month, due):
    assert darf_due_date(date.fromisoformat(month)) == date.fromisoformat(due)
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/bin/pytest tests/test_calendar.py -v`.

- [ ] **Step 3: Implement.** Fixed holidays: 01-01, 04-21, 05-01, 09-07, 10-12, 11-02, 11-15, 11-20, 12-25. Movable, from Easter Sunday (anonymous Gregorian algorithm): Carnival Monday and Tuesday (−48, −47), Good Friday (−2), Corpus Christi (+60). Comment that these are the days banks don't open (Febraban), which is what decides DARF due dates.

- [ ] **Step 4: Run, expect PASS.**

- [ ] **Step 5: Commit** — `git commit -m "Compute business days and the DARF due date"`

---

### Task 3: The monthly tax calculation

**Why:** this is the product. Keeping it pure (operations in, months out) lets every rule be a hand-computed test with its source, and makes edits to old trades fix every later month for free.

**Files:**
- Create: `investtrack/core/tax.py`
- Test: `tests/test_tax.py`

**Interfaces:**
- Consumes: `realized_sales` (Task 1), `darf_due_date` (Task 2), `Operation`, `StockEvent`, `AssetType`.
- Produces:
  ```python
  class TaxClass(StrEnum): STOCK, ETF, BDR, FII, FIXED_INCOME_ETF
  def tax_class(asset_type: AssetType) -> TaxClass          # default mapping, same names
  class TaxGroup(StrEnum): COMUM, FII

  @dataclass(frozen=True)
  class OpeningBalance:
      start: date                  # first day of a month
      comum_loss: Decimal = ZERO   # positive number = loss to offset
      fii_loss: Decimal = ZERO

  @dataclass(frozen=True)
  class GroupMonth:
      result: Decimal        # taxable result of the month (exempt stock gain excluded)
      loss_before: Decimal
      loss_used: Decimal
      loss_after: Decimal
      tax: Decimal

  @dataclass(frozen=True)
  class TaxMonth:
      month: date                  # first day
      sales: list[RealizedSale]    # all sales of the month, fixed-income ETFs included
      excluded: list[str]          # tickers left out (FIXED_INCOME_ETF)
      stock_sales: Decimal         # value of STOCK sales, for the R$ 20,000 limit
      stock_exempt: bool
      comum: GroupMonth
      fii: GroupMonth
      irrf: Decimal                # this month's estimated IRRF
      irrf_used: Decimal
      irrf_carry: Decimal          # left for later months of the same year
      carried_in: Decimal          # DARF under R$ 10 from earlier months
      darf: Decimal                # 0 if under R$ 10
      carried_out: Decimal         # amount passed to the next month
      due_date: date
      same_day_trades: bool        # buy and sell of one ticker on one day
      sales_without_fees: bool

  def monthly_tax(operations: list[Operation], stock_events: Iterable[StockEvent],
                  classes: Mapping[str, TaxClass], opening: OpeningBalance | None,
                  until: date) -> list[TaxMonth]
  ```
  One `TaxMonth` per month from `opening.start` (or the first sale's month when `None`) through `until`'s month, including months with no sales (they carry balances). No months when there are no sales and no opening.

**Rules to implement** (spec "The rules"; put the source in a comment on each):
- Group of a sale: STOCK/ETF/BDR → COMUM, FII → FII, FIXED_INCOME_ETF → excluded (no tax, no IRRF).
- `stock_exempt = stock_sales <= 20000`. If exempt and the month's net STOCK result > 0, it is left out of COMUM; if ≤ 0, it enters COMUM (losses accumulate).
- Per group: `net = result − loss_before`; if `net > 0`: `tax = net × rate`, `loss_used = loss_before`, `loss_after = 0`; else `tax = 0`, `loss_used = min(result, loss_before)` if result > 0 else 0, `loss_after = −net`.
- IRRF: per day, `sum(sale_value of taxed sales) × 0.00005`; a day ≤ 1.00 counts as 0. `available = irrf + carry from earlier months of the same year` (carry resets in January); `irrf_used = min(available, comum.tax + fii.tax)`.
- `due = comum.tax + fii.tax − irrf_used + carried_in`; if `due < 10`: `darf = 0`, `carried_out = due`; else `darf = due`, `carried_out = 0`. `carried_in` does **not** reset in January.

- [ ] **Step 1: Write the failing tests.** Helpers `b(ticker, iso, qty, price)` / `s(...)` building `Operation`s, `CLASSES = {"PETR4": STOCK, "VALE3": STOCK, "BOVA11": ETF, "HGLG11": FII, "IMAB11": FIXED_INCOME_ETF}`, `until=date(2026, 12, 31)`; `m(months, "2026-02")` picks a month. Each test asserts exactly:

| Test | Trades | Assertions |
|---|---|---|
| `test_stock_gain_with_sales_up_to_20000_is_exempt` | PETR4 b 01-02 100@100, s 01-10 100@150 | Jan: `stock_exempt`, `comum.tax == 0`, `irrf == 0` (0.75 ≤ 1), `darf == 0` |
| `test_stock_sales_above_20000_pay_15_percent` | PETR4 b 200@100, s 200@120 (Jan) | `comum.tax == 600`, `irrf == Decimal("1.20")`, `darf == Decimal("598.80")` |
| `test_loss_in_an_exempt_month_offsets_later_gains` | PETR4 b 100@100 01-02, s 01-10 100@90; VALE3 b 02-02 1000@27, s 02-10 1000@30 | Jan: `comum.loss_after == 1000`; Feb: `comum.loss_used == 1000`, `comum.tax == 300`, `irrf == Decimal("1.50")`, `darf == Decimal("298.50")` |
| `test_fii_pays_20_percent_and_keeps_its_own_losses` | PETR4 b 100@100 s 100@90 (Jan); HGLG11 b 10@100 s 10@150 (Jan) | `comum.loss_after == 1000`, `fii.tax == 100`, `darf == 100` |
| `test_etf_gain_is_never_exempt_and_doesnt_count_for_the_limit` | BOVA11 b 50@100, s 50@120 | `stock_sales == 0`, `comum.tax == 150` |
| `test_darf_under_10_is_carried_to_the_next_month` | BOVA11 gain 40 in Jan, gain 40 in Feb | Jan `darf == 0`, `carried_out == 6`; Feb `carried_in == 6`, `darf == 12` |
| `test_carried_darf_crosses_the_year_but_irrf_resets` | 2025-12: BOVA11 gain 40; 2025-11: BOVA11 sold 40000 at cost (irrf 2.00); 2026-01: BOVA11 gain 100 (sale 1000) | Dec 2025 `carried_out == Decimal("4.00")` (6 − 2); Jan 2026 `irrf_used == 0`, `darf == Decimal("19.00")` |
| `test_opening_balance_starts_the_calculation` | PETR4 loss 500 in Jan; VALE3 gain 3000 with sales 30000 in Mar; opening start 2026-03-01, comum_loss 1000 | first month is March; `comum.loss_used == 1000`, `comum.tax == 300` |
| `test_fixed_income_etf_is_left_out` | IMAB11 b 100@100 s 100@150 | `excluded == ["IMAB11"]`, `comum.tax == 0`, `irrf == 0` |
| `test_flags_same_day_buy_and_sell_and_missing_fees` | PETR4 b 01-05 10@10, s 01-05 10@11 (fees 0) | `same_day_trades`, `sales_without_fees` |
| `test_editing_an_old_trade_changes_later_months` | same trades as `test_darf_under_10…`, but Jan gain 80 | Jan `darf == 12`, `carried_out == 0`; Feb `carried_in == 0`, `darf == 0`, `carried_out == 6` |
| `test_no_sales_and_no_opening_means_no_months` | only buys | `== []` |

- [ ] **Step 2: Run, expect FAIL** — `.venv/bin/pytest tests/test_tax.py -v`.
- [ ] **Step 3: Implement** `monthly_tax` and helpers in `investtrack/core/tax.py` (module docstring: rules + sources; constants named as in Global Constraints).
- [ ] **Step 4: Run, expect PASS**, then `.venv/bin/pytest tests/test_architecture.py`.
- [ ] **Step 5: Commit** — `git commit -m "Calculate the monthly income tax on swing-trade sales"`

---

### Task 4: Storage — settings, paid marks, type corrections

**Why:** these three are the only things the user tells the app; everything else is recalculated. The paid mark stores the amount paid, because the page must show "pago R$ X, recalculado R$ Y" when an old trade changes (the spec named only the date; the amount is needed for that message).

**Files:**
- Create: `investtrack/storage/migrations/versions/0006_income_tax.py`
- Modify: `investtrack/storage/models.py`, `investtrack/storage/repository.py`, `investtrack/auth.py` (delete_account), `investtrack/api/routes/auth.py` + `investtrack/api/schemas.py` (export)
- Test: `tests/test_repository.py`, `tests/test_migrations.py`, `tests/test_api.py` (export/deletion)

**Interfaces:**
- Tables (all `user_id` FK users ON DELETE CASCADE, indexed):
  - `tax_settings`: `user_id` PK, `start_month` Date, `comum_loss` SafeDecimal, `fii_loss` SafeDecimal.
  - `darf_payments`: PK (`user_id`, `month` Date), `paid_on` Date, `amount` SafeDecimal.
  - `asset_type_overrides`: PK (`user_id`, `ticker` String(12)), `tax_class` Enum(TaxClass, native_enum=False, length=20).
- Repository:
  ```python
  def get_opening_balance(session, user_id) -> OpeningBalance | None
  def set_opening_balance(session, user_id, opening: OpeningBalance) -> None   # start must be a 1st of month, losses ≥ 0, else ValueError
  def darf_payments(session, user_id) -> dict[date, DarfPaymentRecord]
  def mark_darf_paid(session, user_id, month: date, paid_on: date, amount: Decimal) -> None  # upsert
  def unmark_darf_paid(session, user_id, month: date) -> None
  def tax_classes(session, user_id) -> dict[str, TaxClass]   # default tax_class(asset.asset_type) per traded ticker, overrides applied
  def set_tax_class(session, user_id, ticker: str, tax_class: TaxClass) -> None   # override; deletes it if equal to the default
  def get_monthly_tax(session, user_id, events: EventSource, until: date) -> list[TaxMonth]
  ```
  The override never reaches `StoredEvents.events_for` (spec). Note: the
  spec says the correction also applies to the Carteira's allocation, but
  the Carteira doesn't show asset types today, so the override is used only
  by the tax.

- [ ] **Step 1: Failing tests** — `test_tax_classes_default_to_the_asset_type_and_apply_overrides`, `test_override_equal_to_default_is_removed`, `test_override_is_per_user` (user 2 still sees FII), `test_mark_darf_paid_twice_keeps_the_last`, `test_opening_balance_rejects_a_day_that_is_not_the_first`, `test_get_monthly_tax_uses_overrides` (HGLG11 overridden to ETF → its gain taxed at 15%), migration up/down in `test_migrations.py` like 0005, export contains `tax_settings`, `darf_payments`, `asset_type_overrides`, account deletion leaves no rows in the three tables.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** migration (pattern of `0005`), models, repository functions, deletion (add the three models to the loop in `Auth.delete_account`), export fields.
- [ ] **Step 4: Run all, expect PASS.**
- [ ] **Step 5: Commit** — `git commit -m "Store the opening losses, paid DARFs and type corrections"`

---

### Task 5: API `/tax`

**Why:** the status of a month (paid, overdue…) depends on today and on the paid marks, which the pure core never sees; the router is where they meet.

**Files:**
- Create: `investtrack/api/routes/tax.py`
- Modify: `investtrack/api/app.py` (`ROUTERS`, after `income.router`), `investtrack/api/schemas.py`
- Test: `tests/test_api.py`

**Interfaces:**
- `GET /api/tax/{year}` → `TaxYearOut { year, months: list[TaxMonthOut], comum_loss_end: Money, fii_loss_end: Money, start_month: date | None }`. Months of that year only (from the start month on).
- `TaxMonthOut { month: date, stock_sales, comum_result, comum_tax, fii_result, fii_tax, irrf, darf, carried_out: Money; due_date: date; status: TaxStatus; paid_on: date | None; paid_amount: Money | None; warnings: list[TaxWarning] }`
- `TaxStatus` = `NO_TAX` (darf 0 and carried_out 0) · `CARRIED` (darf 0, carried_out > 0) · `PAID` (marked) · `OVERDUE` (not marked, today > due_date) · `DUE`.
- `TaxWarning` = `SAME_DAY_TRADES` · `SALES_WITHOUT_FEES` · `PAID_AMOUNT_DIFFERS` (marked and `paid_amount != darf` rounded to cents) · `EXCLUDED_ASSETS`.
- `GET /api/tax/{year}/{month}` → `TaxMonthDetailOut` = `TaxMonthOut` + `sales: list[{ticker, tax_class, date, quantity, sale_value, cost, fees, result, group: TaxGroup | None}]` + `comum`/`fii`: `{result, loss_before, loss_used, loss_after, tax}` + `irrf_used`, `irrf_carry`, `carried_in`, `stock_exempt`. 404 `MONTH_NOT_CALCULATED` outside the calculated months.
- `GET|PUT /api/tax/settings` (`{start_month, comum_loss, fii_loss}`; 422 `INVALID_TAX_SETTINGS`), `PUT /api/tax/darf/{year}/{month}` (`{paid_on}`; stores the current `darf`; 422 `NOTHING_TO_PAY` when darf is 0), `DELETE` same path (204), `PUT /api/tax/classes/{ticker}` (`{tax_class}`).
- "today": `date.today()` behind a dependency so tests can fix it.

- [ ] **Step 1: Failing tests** — `test_tax_year_without_sales_is_empty`, `test_tax_year_months_and_status` (one DUE, one OVERDUE with fixed today, one CARRIED), `test_mark_paid_then_edit_trade_shows_paid_amount_differs`, `test_cannot_mark_paid_a_month_with_nothing_to_pay`, `test_tax_detail_lists_sales_with_group`, `test_tax_detail_outside_calculated_months_is_404`, `test_settings_round_trip_and_validation`, `test_tax_class_correction_changes_the_tax`, `test_tax_needs_login` (401).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** schemas and router (pattern of `routes/income.py`, errors via `api_error`).
- [ ] **Step 4: Run all, expect PASS**; `npm --prefix web run gen:api`.
- [ ] **Step 5: Commit** — `git commit -m "Serve the monthly income tax under /api/tax"`

---

### Task 6: Page "Imposto de Renda"

**Why:** the numbers are only worth paying for if each one can be traced: the table answers "how much and when", the detail answers "why".

**Files:**
- Create: `web/src/tax/TaxPage.tsx`, `web/src/tax/TaxMonthDetail.tsx`, `web/src/tax/OpeningBalanceDialog.tsx`, `web/src/tax/TaxPage.test.tsx`
- Modify: `web/src/App.tsx` (nav item `{ path: '/imposto', label: 'Imposto de Renda', … }` after Proventos), `web/src/api/queries.ts` (`useTaxYear(year)`, `useTaxMonth(year, month)`, `useTaxSettings`, `useSetTaxSettings`, `useMarkDarfPaid`, `useUnmarkDarfPaid`, `useSetTaxClass`; all mutations invalidate `['tax']`), `web/src/test/samples.ts` (`taxMonth()` sample), `README.md` (feature list)

**Copy (exact):**
- `SAME_DAY_TRADES`: "Este mês tem compra e venda do mesmo ativo no mesmo dia. Se foi day trade, o InvestTrack não calcula esse imposto."
- `SALES_WITHOUT_FEES`: "Operações importadas da B3 vêm sem taxas, por isso o lucro pode estar um pouco acima do real. Edite as taxas da operação para o valor exato."
- `PAID_AMOUNT_DIFFERS`: "Pago R$ {paid_amount}, recalculado R$ {darf}."
- `EXCLUDED_ASSETS`: "ETFs de renda fixa ficam fora: o imposto é retido na fonte."
- IRRF label: "IRRF (estimado)". Due-date column: "Vence". DARF line in detail: "Código 6015".
- Footer: the existing legal-page sentence about numbers being informative.
- Statuses: NO_TAX "—", CARRIED "Acumula para o mês seguinte", DUE "a pagar" + button "Marcar como pago", PAID "pago ✓" (click to unmark, with `useConfirm`), OVERDUE "vencido" + "Gere a guia com multa e juros no Sicalc da Receita."

- [ ] **Step 1: Failing tests** (fakeApi + renderWithApp, like `IncomePage.test.tsx`): `shows the months of the year with DARF and due date`, `changes year`, `marks a DARF as paid`, `shows the warnings of a month`, `opens the month detail with each sale and its group`, `edits the opening losses`, `corrects an asset type from the detail`, `shows an empty state without sales`.
- [ ] **Step 2: Run, expect FAIL** — `npm --prefix web test -- tax`.
- [ ] **Step 3: Implement** the page with the same cards and table styles as `IncomePage` (layout sketch in the spec), detail in `Modal`.
- [ ] **Step 4: Run all web tests and `npm --prefix web run build`**, then preview (`web` in `.claude/launch.json`) and check /imposto with the demo data.
- [ ] **Step 5: Commit** — `git commit -m "Add the Imposto de Renda page"`
