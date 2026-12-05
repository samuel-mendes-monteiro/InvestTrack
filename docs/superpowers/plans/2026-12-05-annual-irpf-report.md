# Annual IRPF Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **This project is a learning project:** Claude writes the code and explains the non-obvious decisions (tax rules, architecture, tests), never language basics. Each task starts with a **Why** line to explain when the task is done.

**Goal:** A tab "Declaração anual" in `/imposto` with everything needed to fill the IRPF declaration of a base year: Bens e Direitos, Rendimentos Isentos, Tributação Exclusiva and Renda Variável, with CNPJs fetched from B3 and correctable by the user.

**Architecture:** A new pure module `core/irpf.py` turns what already exists (operations, stock events, incomes, fixed income, `monthly_tax` months, DARF marks) into the declaration's lines. CNPJs come from a new B3 lookup cached in `assets`, with per-user corrections. One endpoint `GET /tax/{year}/declaration` composes everything; a React tab shows it with copy buttons.

**Tech Stack:** Python 3.12+, Decimal, SQLAlchemy + Alembic, FastAPI, pytest; React + TypeScript, TanStack Query, openapi-fetch, vitest.

**Spec:** `docs/superpowers/specs/2026-12-05-annual-irpf-report-design.md`

## Global Constraints

- Money is `Decimal`, never float; no rounding in the core (only `Money` in schemas rounds).
- Layers import only downwards: api → storage → sources → core (`tests/test_architecture.py`). `core/irpf.py` and `core/cnpj.py` import only from `core`.
- Nothing calculated is stored. New stored data only: `assets.cnpj`, `assets.cnpj_checked_on`, `cnpj_overrides`, `fixed_income.issuer_cnpj`, `event_sync.first_synced_at`.
- **Never ask for a CNPJ when adding an operation or a fixed-income investment.** The add forms do not change.
- Day trade is not supported. Never add a broker field.
- Codes (from the IRPF 2026 program; confirm each in "Perguntas e Respostas IRPF 2026" and cite it next to the constant): Bens STOCK/UNIT `03-01`, FII `07-03`, ETF `07-09`, FIXED_INCOME_ETF `07-08`, BDR `04-04`, CDB `04-02`, LCI/LCA `04-03`; Isentos dividends `09`, FII income `26`, LCI/LCA `12`, bonus `18`, exempt stock gains `20`; Exclusiva JCP `10`, CDB `06`. If the source says otherwise, the source wins: change the constant and tell the user.
- Lei 15.270/2025 limit: `Decimal("50000")` of DIVIDEND paid by one payer in one month → warning only.
- UI copy in Portuguese. Fixed copy: banner "Códigos da declaração de 2026; confira quando a Receita publicar o programa de 2027."; partial year "Prévia: valores até hoje (dd/mm/aaaa)."; footer as on the monthly tab.
- After any API change: `npm --prefix web run gen:api`, commit `web/openapi.json` and `web/src/api/schema.d.ts`.
- Checks: `.venv/bin/pytest`, `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, `npm --prefix web test`, `npm --prefix web run lint`, `npm --prefix web run typecheck`.
- Tests never hit the network.

## Review Focus

- **B3 down or slow when the tab opens**: the declaration still returns, CNPJs "não encontrado", no retry until the next day. → test in Task 2.
- **A position sold out during the year, with a split before the sale**: Bens shows the split-adjusted cost on 31/12/(Y−1) and zero on 31/12/Y. → test in Task 3.
- **A CDB redeemed in the year, with an earlier partial withdrawal**: both withdrawals are in Exclusiva 06, and Bens shows the value on 31/12/(Y−1) and zero. → test in Task 4.
- **A user correction of a CNPJ to an invalid value** (wrong check digit, or an alphanumeric CNPJ): rejected with 422 or accepted, respectively. → tests in Tasks 1 and 6.
- **A year whose calculation starts mid-year** (start month July): January–June are "antes do início", code 20 counts only calculated months. → test in Task 5.

---

### Task 1: CNPJ validation and the B3 issuer lookup

**Why:** the declaration asks for a CNPJ per asset and per paying source, and the app has none. Validation lives in the pure core (it is a rule, the new alphanumeric CNPJ included); only `sources/b3.py` knows B3's URLs.

**Files:**
- Create: `investtrack/core/cnpj.py`
- Modify: `investtrack/sources/b3.py`
- Test: `tests/test_cnpj.py`, `tests/test_b3.py`

**Interfaces:**
- Produces:
  - `core/cnpj.py`: `normalize_cnpj(text: str) -> str` (strips `. / -` and spaces, uppercases; raises `ValueError` if not 14 chars or check digits wrong); `is_valid_cnpj(text: str) -> bool`; `format_cnpj(cnpj: str) -> str` (`"33.000.167/0001-01"`); `@dataclass(frozen=True) class Issuer: cnpj: str; name: str`.
  - `sources/b3.py`: `B3Client.fetch_issuer(ticker: str, is_fund: bool) -> Issuer | None` (None when B3 doesn't know it; raises `SourceDownError` like `fetch_events`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cnpj.py — IN RFB 2.229/2024: alphanumeric CNPJ; each char is
# worth ord(c) - 48, weights and modulus 11 unchanged.
def test_numeric_cnpj_is_valid():
    assert normalize_cnpj("33.000.167/0001-01") == "33000167000101"


def test_alphanumeric_cnpj_is_valid():
    assert normalize_cnpj("12.abc.345/01de-35") == "12ABC34501DE35"


def test_wrong_check_digit_is_rejected():
    assert not is_valid_cnpj("33.000.167/0001-02")
    with pytest.raises(ValueError):
        normalize_cnpj("33000167000102")


def test_repeated_digits_are_rejected():
    assert not is_valid_cnpj("00000000000000")


def test_format():
    assert format_cnpj("12ABC34501DE35") == "12.ABC.345/01DE-35"
```

In `tests/test_b3.py`, with a fake session returning recorded JSON (same pattern as the existing tests): a company search response containing two companies, where only the one whose `issuingCompany` equals the ticker's first four letters is used (`Issuer("33000167000101", "PETROLEO BRASILEIRO S.A. PETROBRAS")`); a CNPJ missing its leading zero (`"3987364000103"`) is left-padded to 14; an empty result gives `None`; a fund response gives the fund's CNPJ; a connection error raises `SourceDownError`.

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/pytest tests/test_cnpj.py tests/test_b3.py -q`
Expected: FAIL (import errors).

- [ ] **Step 3: Implement `core/cnpj.py`**

Check digits: weights `5,4,3,2,9,8,7,6,5,4,3,2` over the 12 base chars for the first digit, `6,5,4,3,2,9,8,7,6,5,4,3,2` over 13 for the second; remainder < 2 → `0`, else `11 − remainder`. The last two chars must be digits.

- [ ] **Step 4: Implement `fetch_issuer`**

Companies: `/listedCompaniesProxy/CompanyCall/GetInitialCompanies/` with `{"language": "pt-br", "pageNumber": 1, "pageSize": 20, "company": <issuer>}`; pick the result whose `issuingCompany == ticker[:4]`; `cnpj` zero-padded to 14, `companyName` stripped. Funds: find the B3 funds endpoint that returns the fund's CNPJ (open a fund page on B3's site, e.g. HGLG, and see which JSON call carries `cnpj`); record one real response as test JSON. Try the other kind when the first isn't found, as `fetch_events` does. An invalid CNPJ from B3 is treated as not found.

- [ ] **Step 5: Run the tests**

Run: `.venv/bin/pytest tests/test_cnpj.py tests/test_b3.py -q` → PASS.

- [ ] **Step 6: Commit** `Validate CNPJs and look up issuers at B3`

---

### Task 2: Storage — migration 0007, CNPJ cache and corrections

**Why:** the CNPJ from B3 is shared (it belongs to the asset), the correction is per user (one person's mistake must never change another's declaration), and a lookup that failed must not hit B3 again on every opening.

**Files:**
- Create: `investtrack/storage/migrations/versions/0007_irpf.py`, `investtrack/storage/issuers.py`
- Modify: `investtrack/storage/models.py`, `investtrack/storage/repository.py`, `investtrack/storage/events.py`, `investtrack/api/app.py`, `investtrack/api/deps.py`, `investtrack/api/routes/auth.py` (export), `investtrack/api/schemas.py` (`DataExport`), account deletion in `investtrack/auth.py`
- Test: `tests/test_repository.py`, `tests/test_events.py`, `tests/test_migrations.py`, `tests/test_issuers.py`

**Interfaces:**
- Consumes: `Issuer`, `normalize_cnpj` (Task 1); `B3Client.fetch_issuer`.
- Produces:
  - models: `Asset.cnpj: str | None` (String(14)), `Asset.cnpj_checked_on: date | None`; `CnpjOverride(user_id, ticker, cnpj)` table `cnpj_overrides` (PK user_id+ticker, cascade on user delete); `FixedIncomeRecord.issuer_cnpj: str | None`; `EventSync.first_synced_at: datetime`.
  - `storage/issuers.py`: `class IssuerSource(Protocol): def ensure(self, tickers: Iterable[str]) -> None`; `StoredIssuers(engine, fetch_issuer: Callable[[str, bool], Issuer | None], clock: Callable[[], date] = date.today, budget: timedelta = timedelta(seconds=5))`; `StaticIssuers(issuers: Mapping[str, Issuer])` for tests (writes into `assets` on `ensure`).
  - repository: `cnpjs(session, user_id) -> dict[str, str | None]` (override, else asset's, per traded ticker); `set_cnpj_override(session, user_id, ticker, cnpj: str) -> None` (normalizes; `ValueError` if invalid); `delete_cnpj_override(session, user_id, ticker) -> None`; `set_issuer_cnpj(session, user_id, investment_id, cnpj: str | None) -> None`; `first_synced(session, tickers) -> dict[str, datetime]`.
  - deps: `IssuersDep`; `create_app(..., issuers: IssuerSource | None = None)`, default `StoredIssuers(engine, B3Client().fetch_issuer)`.

- [ ] **Step 1: Write the failing tests**
  - `test_ensure_fetches_only_missing_and_unchecked`: two tickers, one with a CNPJ; the fake fetch is called once; `assets.cnpj` and `assets.name` (only when it was empty) are filled.
  - `test_failed_lookup_is_retried_next_day_only`: fetch raises `SourceDownError` → no exception, `cnpj_checked_on` = today; a second `ensure` the same day doesn't call fetch; with the clock a day later it does.
  - `test_budget_stops_lookups`: a fake clock that advances 3 s per fetch with a 5 s budget → only 2 fetches, the rest untouched (not marked checked).
  - `test_override_wins_and_is_per_user` (repository).
  - `test_set_cnpj_override_rejects_invalid`.
  - `test_first_synced_at_is_set_once` (`StoredEvents`: first sync sets both, later syncs only change `synced_at`).
  - migration test: upgrade 0006→0007 backfills `first_synced_at = synced_at`; downgrade drops everything.
  - export includes `cnpj_overrides` and fixed income `issuer_cnpj`; account deletion removes overrides.

- [ ] **Step 2: Run them to see them fail** — `.venv/bin/pytest tests/test_issuers.py tests/test_repository.py tests/test_events.py tests/test_migrations.py -q` → FAIL.

- [ ] **Step 3: Implement** models, migration (same style as `0006_income_tax.py`), `storage/issuers.py`, repository functions, `StoredEvents` change, export, deletion, app/deps wiring. `ensure` uses the asset's own `asset_type` to choose fund vs company (`FUND_TYPES` in `events.py`), skips BDRs (no B3 lookup), and catches `SourceDownError`/`EventsUnavailableError`.

- [ ] **Step 4: Run the whole Python suite** — `.venv/bin/pytest -q` → PASS.

- [ ] **Step 5: Commit** `Store CNPJs from B3 with per-user corrections`

---

### Task 3: Core — Bens e Direitos of B3 assets

**Why:** each asset held on 31/12 of either year is a line, with the same average price as the Carteira (one calculation, never two).

**Files:**
- Create: `investtrack/core/irpf.py`
- Test: `tests/test_irpf.py`

**Interfaces:**
- Consumes: `calculate_position`, `Operation`, `StockEvent` (portfolio); `TaxClass` (tax).
- Produces:
  - constants `ASSET_CODES: dict[TaxClass, tuple[str, str]]` (see Global Constraints), `CODES_YEAR = 2026`.
  - `@dataclass(frozen=True) class AssetItem: ticker: str; tax_class: TaxClass; group: str; code: str; quantity_before: Decimal; cost_before: Decimal; quantity: Decimal; avg_price: Decimal; cost: Decimal`
  - `asset_items(operations: list[Operation], stock_events: Iterable[StockEvent], classes: Mapping[str, TaxClass], year: int, end: date) -> list[AssetItem]` — "before" is 31/12/(year−1), "now" is `end` (31/12/year, or today for the current year). Items with both quantities zero are left out. Sorted by (group, code, ticker).

- [ ] **Step 1: Write the failing tests** (module docstring cites "Perguntas e Respostas IRPF 2026", Bens e Direitos)
  - `test_cost_is_quantity_times_average_price_with_fees`: buy 100 PETR4 at 30 with fees 25 on 2025-03-10 and 100 at 32 on 2026-02-10 → before `qty 100, cost 3025.00`; now `qty 200, avg 31.125, cost 6225.00`.
  - `test_position_sold_out_in_the_year_keeps_previous_value`: and with a 1:2 split on 2025-06-30 before the sale: buy 100 at 30 on 2025-01-10, split, sell 200 on 2026-05-05 → before `qty 200, cost 3000`; now `qty 0, cost 0`.
  - `test_asset_bought_after_the_year_is_left_out`; `test_asset_sold_before_the_year_is_left_out`.
  - `test_codes_per_tax_class`: one ticker per class → `(03,01)` stock and unit, `(07,03)` FII, `(07,09)` ETF, `(07,08)` fixed-income ETF, `(04,04)` BDR.
  - `test_partial_year_uses_end_date`: an op after `end` is ignored.

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_irpf.py -q` → FAIL.

- [ ] **Step 3: Implement** with `calculate_position` on operations dated ≤ the day and events with `record_date ≤` the day (events apply at the end of their record date).

- [ ] **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `Compute Bens e Direitos for B3 assets`

---

### Task 4: Core — fixed income and income lines

**Why:** fixed income is valued by formula, not by trades, and its income counts only on redemption; dividends, JCP, FII income and bonuses count by payment (or record) date and are grouped by who paid them.

**Files:**
- Modify: `investtrack/core/irpf.py`
- Test: `tests/test_irpf.py`

**Interfaces:**
- Consumes: `FixedIncome`, `Product`, `value_on`, `partial_valuations`, `taxes`, `Valuation` (fixed_income); `Income`, `IncomeType` (income); `AppliedStockEvent`, `StockEventType` (portfolio).
- Produces:
  - `FIXED_INCOME_CODES: dict[Product, tuple[str, str]]`; `class Line(StrEnum)`: `DIVIDENDS = "09"`, `FII_INCOME = "26"`, `LCI_LCA = "12"`, `BONUS = "18"`, `EXEMPT_STOCK_GAINS = "20"`, `JCP = "10"`, `FIXED_INCOME = "06"`; `ISENTOS = {DIVIDENDS, FII_INCOME, LCI_LCA, BONUS, EXEMPT_STOCK_GAINS}`, `EXCLUSIVA = {JCP, FIXED_INCOME}`.
  - `@dataclass(frozen=True) class FixedIncomeItem: key: int; name: str; product: Product; group: str; code: str; value_before: Decimal; value: Decimal; estimated: bool`
  - `fixed_income_items(investments: Mapping[int, FixedIncome], year: int, end: date, business_days: list[date], cdi: dict[date, Decimal], ipca: dict[date, Decimal]) -> list[FixedIncomeItem]` — gross value on each day while held (start ≤ day < redemption or maturity), else 0; `estimated` from `is_estimated` on `end`; both zero → left out.
  - `@dataclass(frozen=True) class Redemption: key: int; product: Product; day: date; gross: Decimal; principal: Decimal; iof: Decimal; ir: Decimal` with properties `gain = gross − principal` and `net_gain = gain − iof − ir`.
  - `redemptions(investments, year, end, business_days, cdi, ipca) -> list[Redemption]` — partial withdrawals (`partial_valuations`) and the final redemption (on `redeemed_on` or maturity, value of what was left) with day in `year` and ≤ `end`.
  - `@dataclass(frozen=True) class IncomeLine: line: Line; payer: str; tickers: tuple[str, ...]; amount: Decimal` — `payer` is the CNPJ when known, else the ticker (fixed income: the bank CNPJ, else `"fixed:<key>"`).
  - `income_lines(incomes: list[Income], classes: Mapping[str, TaxClass], payer_of: Mapping[str, str], bonuses: list[AppliedStockEvent], redemptions: list[Redemption], bank_of: Mapping[int, str], exempt_stock_gains: Decimal, year: int) -> tuple[list[IncomeLine], list[str]]` — lines sorted by (line, payer); the second value is tickers whose income has no line (BDR, ETF, FIXED_INCOME_ETF; "revisar").
  - `large_dividend_payers(incomes: list[Income], payer_of: Mapping[str, str], year: int) -> list[tuple[str, date]]` — (payer, first day of month) where DIVIDEND gross > 50000.

- [ ] **Step 1: Write the failing tests** (cite the Receita source of each line in a comment)
  - `test_dividends_add_up_per_payer`: PETR3 and PETR4 sharing one CNPJ, R$ 100 + R$ 50 paid in 2026, one paid 2025-12-30 (left out) → one `09` line of 150 with both tickers.
  - `test_income_counts_by_payment_date`: record date 2025-12-20, paid 2026-01-15 → counts in 2026.
  - `test_jcp_is_net`: JCP of 1000 with 150 withheld → `10` line of 850.
  - `test_fii_income_line_26`; `test_payer_without_cnpj_uses_ticker`.
  - `test_bdr_and_etf_income_go_to_review`.
  - `test_bonus_at_attributed_cost`: 100 shares, 10% bonus with `unit_cost` 12.50 on 2026-04-30 → `18` line of 125.00; a bonus with cost 0 → no line.
  - `test_cdb_value_on_both_dates_and_redemption`: a CDB of 10,000 at 100% CDI with a 3-day hand-built CDI series ending in the year (same style as `tests/test_fixed_income.py`): started 2025-12-29, CDI known on 2025-12-29, 2025-12-30 and 2026-01-02, redeemed 2026-01-05 (IR 22.5%, IOF by `iof_rate`); `value_before` and the redemption's gross, IOF and IR are worked out by hand in a comment; the `06` line equals `net_gain`.
  - `test_partial_and_final_redemption_both_count`; `test_lci_gain_goes_to_line_12` (no IOF/IR).
  - `test_investment_started_in_the_year_has_zero_before`.
  - `test_large_dividend_month_is_flagged`: 50,000.00 → not flagged; 50,000.01 → flagged (Lei 15.270/2025: "superior a R$ 50.000,00").

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `Compute fixed income and income lines of the declaration`

---

### Task 5: Core — Renda Variável rows and exempt stock gains

**Why:** the program asks Comum and FII on separate screens, each with its own IRRF and tax paid, while the app has one of each per month. The split must always add up to the monthly page.

**Files:**
- Modify: `investtrack/core/irpf.py`
- Test: `tests/test_irpf.py`

**Interfaces:**
- Consumes: `TaxMonth`, `TaxGroup`, `tax_group` (tax).
- Produces:
  - `@dataclass(frozen=True) class VariableIncomeMonth: month: date; calculated: bool; comum_result: Decimal; fii_result: Decimal; comum_irrf: Decimal; fii_irrf: Decimal; comum_paid: Decimal | None; fii_paid: Decimal | None; comum_loss_before: Decimal; fii_loss_before: Decimal`
  - `variable_income(months: list[TaxMonth], classes: Mapping[str, TaxClass], paid: Mapping[date, Decimal], year: int) -> list[VariableIncomeMonth]` — always 12 rows; months not in `months` have `calculated=False` and zeros.
  - `exempt_stock_gains(months: list[TaxMonth], classes: Mapping[str, TaxClass], year: int) -> Decimal`
  - `possibly_missing_income(first_held: Mapping[str, date], first_synced: Mapping[str, date]) -> list[str]` — tickers where `first_synced − 365 days > first_held`.

Split rule (spec, "my call"): IRRF by each group's share of the month's taxed sale value; paid by each group's share of the month's tax (`comum.tax`, `fii.tax`); when both taxes are zero, all paid goes to Comum. Compute Comum's share; FII = total − Comum, so the two always add up.

- [ ] **Step 1: Write the failing tests**
  - `test_rows_take_results_from_monthly_tax`: a Comum sale with result 1000 and an FII sale with result −200 in March → March row `comum_result 1000`, `fii_result -200`.
  - `test_irrf_split_by_sale_value`: same day, stock sale 30,000 and FII sale 10,000 → IRRF 2.00 → comum 1.50, fii 0.50.
  - `test_paid_split_by_tax`: comum tax 300, fii tax 100, paid 400 → 300 / 100.
  - `test_paid_with_no_tax_goes_to_comum`.
  - `test_months_before_the_start_are_not_calculated`: opening start July → Jan–Jun `calculated False`; July `comum_loss_before` = opening Comum loss.
  - `test_exempt_gains_sum_only_exempt_months_with_gain`: Feb stock sales 15,000 with gain 2,000 (exempt), Mar 15,000 with loss −500 (exempt, not counted), Apr 25,000 with gain 3,000 (taxed) → 2,000. (IN RFB 1.585/2015 art. 59; Perguntas e Respostas IRPF.)
  - `test_possibly_missing_income`.

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `Compute Renda Variável rows and exempt stock gains`

---

### Task 6: API — declaration and CNPJ endpoints

**Why:** one endpoint composes the declaration, so the numbers come from one moment and agree with each other.

**Files:**
- Create: `investtrack/api/routes/declaration.py` (router prefix `/tax`, tag `tax`)
- Modify: `investtrack/api/schemas.py`, `investtrack/api/app.py` (include router), `investtrack/api/routes/fixed_income.py`, `web/openapi.json`, `web/src/api/schema.d.ts`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: everything from Tasks 2–5; `repository.get_monthly_tax`, `darf_payments`, `computed_incomes` + manual incomes, `get_applied_stock_events`, `list_fixed_income`, `cnpjs`, `first_synced`; `views.business_days`, `views.sync_market_data`.
- Produces:
  - `GET /tax/{year}/declaration` → `DeclarationOut { year, partial: bool, end: date, codes_year: int, assets: list[AssetItemOut], fixed_income: list[FixedIncomeItemOut], isentos: list[IncomeLineOut], exclusiva: list[IncomeLineOut], variable_income: list[VariableIncomeMonthOut], warnings: list[DeclarationWarningOut] }`. `AssetItemOut` adds `cnpj: str | None`, `name: str | None`; `FixedIncomeItemOut` adds `id`, `cnpj`; `IncomeLineOut` has `line`, `cnpj: str | None`, `name: str | None`, `tickers`, `amount`. FII paid/IRRF are rounded as `cents(total) − cents(comum)`.
  - `DeclarationWarningOut { code: Literal["MISSING_CNPJ", "INCOME_MAYBE_MISSING", "LARGE_DIVIDENDS", "INCOME_TO_REVIEW", "BEFORE_START", "MONTHLY"], tickers: list[str], months: list[date] }` (MONTHLY carries the monthly page's warnings of the year).
  - `PUT /tax/cnpj/{ticker}` body `{cnpj}` → 200 `{ticker, cnpj}`; 404 `TICKER_NOT_TRADED`; 422 `INVALID_CNPJ`. `DELETE /tax/cnpj/{ticker}` → 204.
  - `PUT /fixed-income/{id}/cnpj` body `{cnpj: str | null}` → the updated `FixedIncomeOut` (which gains `issuer_cnpj`); 422 `INVALID_CNPJ`.

- [ ] **Step 1: Write the failing tests** with `StaticEvents`, `StaticIssuers` and a fixed today:
  - a user with one stock, one FII, one CDB, dividends and a JCP → each section has the expected lines and CNPJs (raw 14 chars; the page formats them).
  - B3 fake raising on every lookup → 200, `MISSING_CNPJ` warning.
  - a user with nothing → 200, empty sections, 12 uncalculated rows.
  - current year → `partial: true`, `end` = today.
  - CNPJ PUT valid / invalid / unknown ticker; DELETE restores B3's; another user doesn't see the override.
  - fixed-income CNPJ PUT and clearing it with null.

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement**; call `issuers.ensure(traded tickers)` before reading CNPJs; `sync_market_data` from the earliest investment start, as `list_fixed_income` does.

- [ ] **Step 4: Run** `.venv/bin/pytest -q` → PASS; `npm --prefix web run gen:api`.

- [ ] **Step 5: Commit** `Serve the annual declaration and CNPJ corrections`

---

### Task 7: Web — the "Declaração anual" tab

**Why:** the user copies field by field into the Receita's program; every value must be one click away and the CNPJ editable right where it is missing.

**Files:**
- Create: `web/src/tax/DeclarationTab.tsx`, `web/src/tax/CnpjDialog.tsx`, `web/src/tax/CopyButton.tsx`, `web/src/tax/DeclarationTab.test.tsx`
- Modify: `web/src/tax/TaxPage.tsx` (tabs "Mensal" | "Declaração anual", shared year selector), `web/src/tax/labels.ts` (line and code labels, warning texts), `web/src/api/queries.ts`, `web/src/format.ts` (`formatCnpj`, `plainBrl` → `"6050,00"`)

**Interfaces:**
- Consumes: the Task 6 endpoints through `queries.ts`.
- Produces: `useDeclaration(year)`, `useSetCnpj()`, `useClearCnpj()`, `useSetIssuerCnpj()` (invalidate `['tax','declaration',year]` and `['fixed-income']`).

- [ ] **Step 1: Write the failing tests** (vitest, mocked API, like `TaxPage.test.tsx`)
  - the tab shows the four sections; an asset line shows `03-01`, the formatted CNPJ, the Discriminação and both values.
  - "Copiar" writes `6050,00` to the clipboard, also when values are hidden by the privacy toggle.
  - a missing CNPJ shows "CNPJ não encontrado" and "[informar]"; saving an invalid CNPJ shows the API's error; a valid one calls PUT.
  - current year shows the "Prévia" banner; the codes banner is always there.
  - a row "antes do início" links to the opening dialog.

- [ ] **Step 2: Run** `npm --prefix web test` → FAIL. **Step 3: Implement** — Discriminação: `"{qty} {ações|cotas|BDRs} {TICKER} — {name}. Custo médio R$ {avg}."`, for sold-out positions `"... vendidas em {ano}."` (wording may be refined; keep it in `labels.ts`). **Step 4: Run** → PASS.

- [ ] **Step 5: Commit** `Show the annual declaration tab`

---

### Task 8: Final verification

- [ ] Run every check in Global Constraints; all green.
- [ ] Start the app with the dev data, open `/imposto` → "Declaração anual" for 2026 and the previous year in the browser; screenshot.
- [ ] Commit any fix; nothing is pushed.
