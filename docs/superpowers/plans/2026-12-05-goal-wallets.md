# Goal Wallets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user split operations, fixed income and manual income into wallets (carteiras) with an optional goal (amount + month), pick a wallet in a top-bar selector that scopes every page except Imposto, and see each goal's progress.

**Architecture:** `wallet_id` (NULL = Geral) on `operations`, `fixed_income`, `incomes`, plus a `wallets` table. Read endpoints take an optional `wallet` query param (absent = everything); the repository filters rows and hands the same lists to the unchanged `core` calculations. Stock events are shared out across "buckets" (each wallet, and Geral's own rows) by a new pure `core/buckets.py`, so buckets always add up to the total. Validation of any write runs on every bucket of the touched ticker.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, pytest; React 19 + TS, TanStack Query, openapi-fetch, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-05-goal-wallets-design.md` — read it before any task.

## Global Constraints

- Layers api → storage → sources → core (`tests/test_architecture.py`); `core` never imports from storage/api and never says "wallet": it uses opaque bucket keys.
- Decimal everywhere, never float. Nothing computed is stored.
- Two meanings of "Geral", kept apart in names: a **read scope** `wallet_id: int | None` where `None` = everything; a **bucket key** `bucket: int | None` where `None` = Geral's own rows (`wallet_id IS NULL`).
- Bucket order (for share-out ties and for errors): Geral's own (`None`) first, then wallets by ascending id.
- Error codes (stable, translated in `web/src/api/errors.ts`): `WALLET_NOT_FOUND` (404, also another user's wallet), `WALLET_NAME_TAKEN` (409, also "Geral" in any case/spacing), `INVALID_GOAL` (422). Existing `INSUFFICIENT_POSITION` / `EDIT_BREAKS_HISTORY` / `DELETE_BREAKS_LATER_SALE` gain an optional `elsewhere: [{wallet_id, quantity}]` detail.
- Wallet name: trimmed, 1–40 chars, unique per user case-insensitively.
- Goal: `goal_amount > 0` and `goal_date` (stored as the 1st of the month) both set or both null.
- Import row statuses: `NEW`, `DUPLICATE`, `CONFLICT`, `REJECTED`, `IMPORTED`.
- Imposto (monthly tax and annual declaration) always uses all rows; never pass a wallet to it.
- Copy on screen is Portuguese ("carteira", "Geral", "O imposto considera todas as carteiras."); code, comments and commits in English.
- Tests never touch the network. Migration tested on SQLite and on Postgres via `TEST_DATABASE_URL`.
- Commits: only when the user allows. Each "Commit" step below means: stop and leave the diff for review if commits are not allowed.

## Review Focus

1. Another user's wallet id in `?wallet=`, in a body `wallet_id`, or as a move target → 404 `WALLET_NOT_FOUND`, never data. (Task 6 test `test_other_users_wallet_is_not_found_everywhere`.)
2. A buy added/edited/moved in wallet A before a bonus can take the leftover share from wallet B and break B's later sale → the write is refused. (Task 4 test `test_write_that_steals_a_leftover_share_is_refused`.)
3. The selected wallet in localStorage no longer exists (deleted, or saved by another account on this browser) → the app falls back to Geral instead of erroring forever. (Task 8 test `falls back to Geral when the saved wallet is gone`.)
4. A wallet with a goal whose current value is unknown (missing quote or CDI still syncing) → progress fields null, no crash, card says the value is updating. (Task 2 test `test_unknown_current`, Task 6 test `test_wallet_progress_unknown_while_quote_missing`.)
5. Deleting a wallet that holds sales and manual income → everything lands in Geral and Geral's own bucket stays valid. (Task 5 test `test_delete_wallet_moves_everything_to_geral`.)

---

### Task 1: Bucket share-out of stock events (core)

**Files:**
- Modify: `investtrack/core/portfolio.py` (`StockEvent`, `apply_stock_event`)
- Create: `investtrack/core/buckets.py`
- Test: `tests/test_buckets.py`, `tests/test_portfolio.py`

**Interfaces:**
- Produces:
  - `StockEvent.extra: Decimal = ZERO` — whole shares added after the floor (a bucket's share of the leftover). Validated as Decimal, `>= 0`.
  - `apply_stock_event`: `new_quantity = floor(exact) + event.extra`; average price stays `total_cost / exact` (the extra shares come at that average). Zero result still returns `(ZERO, ZERO)`.
  - `share_out(by_bucket: Mapping[K, list[Operation]], stock_events: Iterable[StockEvent]) -> dict[K, list[StockEvent]]` — one ticker's operations per bucket (each list ordered by entry); returns, for every key, that ticker's events with `extra` set. Keys keep the mapping's order; ties go to the earlier key.
  - `class BucketPositionError(InsufficientPositionError)` with `bucket: K` and `elsewhere: dict[K, Decimal]` (the other buckets' quantity at the end of the failing sale's date, zero ones left out).
  - `check_buckets(by_bucket: Mapping[K, list[Operation]], stock_events: Iterable[StockEvent]) -> dict[K, list[StockEvent]]` — runs `share_out`, then `calculate_position` on every non-empty bucket with its own events; re-raises an `InsufficientPositionError` as `BucketPositionError`; returns the shared-out events.

- [ ] **Step 1: Write the failing tests**

In `tests/test_portfolio.py`:
```python
def test_extra_shares_are_added_after_the_floor():
    event = StockEvent(
        "ITSA4", StockEventType.BONUS, date(2026, 3, 1), Decimal("1.1"), extra=Decimal("1")
    )
    qty, avg = apply_stock_event(Decimal("7"), Decimal("10"), event)
    assert qty == Decimal("8")
    assert avg == Decimal("70") / Decimal("7.7")
```
In `tests/test_buckets.py` (ops on 2026-01-05, 10% bonus recorded 2026-03-01):
```python
def test_leftover_goes_to_the_largest_fraction():
    events = share_out({None: [buy(15)], 3: [buy(7)]}, [bonus("1.1")])
    assert events[None][0].extra == 0 and events[3][0].extra == 1
    assert qty(None) + qty(3) == calculate_position([buy(22)], [bonus("1.1")]).quantity  # 24


def test_tie_goes_to_the_first_key():  # 5 and 5 with 1.1 -> 5.5 + 5.5 = 11, floors 5 + 5
    events = share_out({None: [buy(5)], 4: [buy(5)]}, [bonus("1.1")])
    assert [events[None][0].extra, events[4][0].extra] == [1, 0]


def test_buckets_always_add_up_to_the_total():  # parametrize over splits, reverse splits, sales between events
    ...


def test_bucket_without_shares_on_the_record_date_gets_nothing(): ...


def test_check_buckets_names_the_bucket_and_what_is_elsewhere():
    with pytest.raises(BucketPositionError) as e:
        check_buckets({None: [buy(40), sell(100)], 7: [buy(60)]}, [])
    assert e.value.bucket is None and e.value.elsewhere == {7: Decimal("60")}
```
(`buy`, `sell`, `bonus`, `qty` are small local helpers.)

- [ ] **Step 2: Run them to verify they fail**

Run: `pytest tests/test_buckets.py tests/test_portfolio.py -q`
Expected: FAIL (`extra` unknown; `investtrack.core.buckets` missing).

- [ ] **Step 3: Implement**

`share_out` walks the events in record-date order. For each event, each bucket's quantity before it is its position at the end of the record date with the events already shared out; `exact = q × multiplier`; `leftover = floor(Σ exact) − Σ floor(exact)`; give one extra share to each of the `leftover` buckets with the largest `exact − floor(exact)`, ties by key order. Module docstring: why buckets exist (B3 rounds the CPF total) and that keys are opaque.

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_buckets.py tests/test_portfolio.py tests/test_income.py tests/test_performance.py -q`
Expected: PASS (existing tests untouched by `extra = 0`).

- [ ] **Step 5: Commit** — `Share stock events out across buckets`

---

### Task 2: Goal progress (core)

**Files:**
- Create: `investtrack/core/goals.py`
- Test: `tests/test_goals.py`

**Interfaces:**
- Produces:
```python
@dataclass(frozen=True)
class GoalProgress:
    current: Decimal | None
    left: Decimal | None        # max(goal - current, 0)
    progress: Decimal | None    # current / goal * 100, not capped
    months_left: int            # goal month and current month both counted; 0 once past
    reached: bool               # current >= goal
    past_deadline: bool         # goal month < current month and not reached

def goal_progress(current: Decimal | None, goal_amount: Decimal, goal_month: date, today: date) -> GoalProgress
```

- [ ] **Step 1: Write the failing tests**
```python
def test_months_left_counts_both_months():
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2026, 12, 5)).months_left == 13
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2027, 12, 31)).months_left == 1
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2028, 1, 1)).months_left == 0

def test_left_and_progress():
    p = goal_progress(D("82000"), D("100000"), date(2030, 12, 1), date(2026, 12, 5))
    assert (p.left, p.progress, p.reached) == (D("18000"), D("82"), False)

def test_above_the_goal():  # left 0, progress 120, reached True, past_deadline False even when late
def test_past_deadline_only_when_not_reached():
def test_unknown_current():  # current None -> left/progress None, reached False, past_deadline still from the date
```

- [ ] **Step 2: Run** `pytest tests/test_goals.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `goal_progress` in `investtrack/core/goals.py`.
- [ ] **Step 4: Run** `pytest tests/test_goals.py -q` → PASS.
- [ ] **Step 5: Commit** — `Compute a goal's progress`

---

### Task 3: Import duplicates by sum, CONFLICT status (core)

**Files:**
- Modify: `investtrack/core/statement_import.py`
- Test: `tests/test_b3_statement.py` (where `plan_import` is tested today)

**Interfaces:**
- Produces:
  - `Status.CONFLICT = "CONFLICT"`.
  - `plan_import(existing: list[Operation], rows: list[StatementRow], stock_events: Iterable[StockEvent] = (), validate: Callable[[str, list[Operation]], None] | None = None) -> list[PlannedRow]`.
    `existing` = every operation of the user, all buckets. Matching groups by `(date, op_type, ticker, price.normalize())` with the group's unmatched quantity: covers the row → `DUPLICATE` (subtract); covers part → `CONFLICT` (group set to 0); nothing → `NEW`. `CONFLICT` rows are never imported and never validated.
    `validate(ticker, new_ops)` raises `InsufficientPositionError` when that ticker's new rows can't be added; default = today's check (`calculate_position(existing_of_ticker + new, stock_events)`).

- [ ] **Step 1: Write the failing tests**
```python
def test_split_by_hand_is_a_duplicate():  # existing buy 60 + buy 40, row buy 100 -> DUPLICATE
def test_partly_entered_is_a_conflict():  # existing buy 60, row buy 100 -> CONFLICT, not NEW
def test_one_to_one_cases_unchanged():    # existing tests keep passing; two identical rows vs one existing -> DUPLICATE, NEW
def test_rows_after_a_conflict_in_the_same_group_are_new():  # existing 60; rows 100, 100 -> CONFLICT, NEW
def test_custom_validate_is_used():  # validate raising for "ITSA4" rejects only ITSA4's NEW rows
```
- [ ] **Step 2: Run** `pytest tests -q -k "import"` → FAIL.
- [ ] **Step 3: Implement**; update the module docstring (sum matching, why: trades split by hand across wallets).
- [ ] **Step 4: Run** `pytest tests -q -k "import"` → PASS.
- [ ] **Step 5: Commit** — `Match imported trades by sum and flag partial matches`

---

### Task 4: Schema, migration 0008 and bucket-aware operations (storage)

**Files:**
- Create: `investtrack/storage/migrations/versions/0008_wallets.py`
- Modify: `investtrack/storage/models.py`, `investtrack/storage/repository.py`
- Test: `tests/test_migrations.py`, `tests/test_repository.py`

**Interfaces:**
- Consumes: Task 1 (`share_out`, `check_buckets`, `BucketPositionError`).
- Produces:
  - Model `Wallet` (`wallets`: `id`, `user_id` FK users ondelete CASCADE indexed, `name` String(40), `goal_amount` SafeDecimal null, `goal_date` Date null, `created_at` DateTime tz).
  - `wallet_id: Mapped[int | None]` (FK `wallets.id`, indexed) on `OperationRecord`, `FixedIncomeRecord`, `IncomeRecord`.
  - Read scope argument `wallet_id: int | None = None` (None = everything) added, keyword-only, to: `list_operations`, `operations_and_stock_events`, `get_portfolio`, `get_applied_stock_events`, `list_incomes`, `computed_incomes`, `list_fixed_income`.
    With a wallet, `operations_and_stock_events` returns that wallet's operations and, per ticker, the events from `share_out` over all buckets of that ticker.
  - Write bucket argument `bucket: int | None = None` (None = Geral's own) added, keyword-only, to `add_operation`, `add_income`, `add_fixed_income`. `update_operation` keeps the record's bucket unless `bucket=` is passed (use a module sentinel `KEEP` as default).
  - Every operation write validates **every bucket** of each touched ticker with `check_buckets` (manual incomes checked per bucket with `check_incomes`). `BucketPositionError` propagates (it is an `InsufficientPositionError`, so routes keep working).

- [ ] **Step 1: Write the failing migration tests**
```python
def test_wallets_come_and_go_with_0008(engine):
    # upgrade to 0007 with an operation, an income and a fixed income row; upgrade 0008:
    # table wallets exists, the three tables have wallet_id, old rows have wallet_id NULL;
    # downgrade 0007: table and columns gone, rows intact
```
Update the existing head assertion (`== "0007"`) to `"0008"`.

- [ ] **Step 2: Write the failing repository tests**
```python
def test_portfolio_of_a_wallet_has_only_its_operations()
def test_no_wallet_means_everything()
def test_sale_is_checked_in_its_own_bucket()          # 40 in Geral, 60 in wallet: sell 100 in Geral -> BucketPositionError, elsewhere {w: 60}
def test_write_that_steals_a_leftover_share_is_refused():
    # Geral 15, wallet B 7, 10% bonus: 16.5 and 7.7 -> the leftover share goes to B (8),
    # and B sells 8 after the bonus. Adding a buy of 2 to Geral before the event makes
    # 18.7 and 7.7: a tie, the leftover goes to Geral, B has 7 -> its sale breaks.
    # add_operation raises BucketPositionError (bucket B) and nothing is saved.
def test_wallet_positions_add_up_to_geral_after_a_bonus()
def test_computed_income_of_a_wallet_uses_its_quantity()
def test_manual_income_needs_a_position_in_its_bucket()
```

- [ ] **Step 3: Run** `pytest tests/test_migrations.py tests/test_repository.py -q` → FAIL.

- [ ] **Step 4: Implement** the model, migration (plain `add_column` with `sa.ForeignKey` like 0007's comment explains; `create_index` per column; downgrade with batch for SQLite drop-column), and repository changes. Factor one helper for "this ticker's operations grouped by bucket, in (date, id) order, with an optional replacement/removal/addition" so add, update, delete and (Task 5) move share it.

- [ ] **Step 5: Run** `pytest -q` → PASS (whole suite: tax and IRPF must be unchanged).

- [ ] **Step 6: Commit** — `Add wallets to the schema and validate operations per bucket`

---

### Task 5: Wallet CRUD, moves and import into a bucket (storage)

**Files:**
- Create: `investtrack/storage/wallets.py`
- Modify: `investtrack/storage/repository.py` (import, moves), `investtrack/auth.py` only if adoption needs it (it should not)
- Test: `tests/test_wallets.py`

**Interfaces:**
- Consumes: Task 3 (`plan_import(..., validate=)`), Task 4.
- Produces (in `storage/wallets.py`):
  - `class WalletNotFoundError(LookupError)`, `class WalletNameTakenError(ValueError)`, `class InvalidGoalError(ValueError)`.
  - `list_wallets(session, user_id) -> list[Wallet]` (by id), `get_wallet(session, user_id, wallet_id) -> Wallet` (raises NotFound for missing or other user's), `create_wallet(session, user_id, name: str, goal_amount: Decimal | None, goal_month: date | None) -> Wallet`, `update_wallet(session, user_id, wallet_id, name, goal_amount, goal_month) -> Wallet`, `delete_wallet(session, user_id, wallet_id) -> None` (sets `wallet_id = NULL` on its operations, fixed income and incomes, then deletes; one commit).
  - `goal_month` is normalized to the 1st.
- Produces (in `repository.py`):
  - `move_operations(session, user_id, operation_ids: list[int], bucket: int | None, events) -> None` — all or nothing; unknown/foreign id → `OperationNotFoundError`; validates source and target buckets of every touched ticker; moves a ticker's manual incomes of the source bucket along when every operation of that ticker in that bucket moves.
  - `move_income(session, user_id, income_id, bucket) -> None` (checks the position in the target bucket), `move_fixed_income(session, user_id, investment_id, bucket) -> None`.
  - `plan_statement_import(..., *, bucket: int | None = None)` / `import_statement(..., *, bucket=None)` — duplicates against all operations, validation via `check_buckets` with the new rows in `bucket`; NEW rows saved with that `wallet_id`.
- Callers pass `bucket` already checked to belong to the user (Task 6 does it via a dependency); storage functions that take a wallet id from outside call `get_wallet` first.

- [ ] **Step 1: Write the failing tests**
```python
def test_name_is_trimmed_and_unique_case_insensitively()   # " Viagem " then "viagem" -> WalletNameTakenError
def test_geral_is_a_reserved_name()                          # "GERAL", " geral " -> WalletNameTakenError
def test_goal_needs_amount_and_month_together()              # one without the other, amount <= 0 -> InvalidGoalError
def test_other_users_wallet_is_not_found()
def test_delete_wallet_moves_everything_to_geral()           # wallet with buy, sell, manual income, fixed income
def test_move_that_breaks_the_source_is_refused_atomically() # move the buy out, sale stays -> error, nothing moved
def test_move_carries_manual_income_when_the_whole_ticker_moves()
def test_import_into_a_wallet_saves_there_and_sees_duplicates_elsewhere()
```
- [ ] **Step 2: Run** `pytest tests/test_wallets.py -q` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Create, edit, delete wallets and move rows between them`

---

### Task 6: API

**Files:**
- Create: `investtrack/api/routes/wallets.py`
- Modify: `investtrack/api/deps.py`, `investtrack/api/app.py` (router), `investtrack/api/schemas.py`, `investtrack/api/errors.py`, `investtrack/api/views.py`, routes `portfolio.py`, `performance.py`, `income.py`, `operations.py`, `fixed_income.py`, `imports.py`, `auth.py` (export)
- Test: `tests/test_api.py` (or a new `tests/test_api_wallets.py`), `tests/test_openapi.py` if it pins paths

**Interfaces:**
- Consumes: Tasks 2, 4, 5.
- Produces:
  - `WalletDep` in `deps.py`: reads optional query `wallet: int | None`, returns it after `get_wallet` (404 `WALLET_NOT_FOUND`), `None` when absent.
  - `views.current_value(session, user_id, prices, events, market, background, wallet_id: int | None) -> Decimal | None` — open positions at the quote + active fixed income net; `None` if any is unknown. `GET /portfolio` reuses it for its totals logic where it fits.
  - Schemas: `WalletIn {name: str, goal_amount: Decimal | None, goal_month: date | None}`; `WalletOut {id, name, goal_amount, goal_month, current, left, progress, months_left, reached, past_deadline}` (progress fields null without a goal; `current` always present, null if unknown); `MoveIn {ids: list[int] (min 1), wallet_id: int | None}`; `WalletTargetIn {wallet_id: int | None}`. `wallet_id: int | None` added to `OperationOut`, `IncomeOut` (null for computed income), `FixedIncomeOut`; optional `wallet_id: int | None = None` to `OperationCreate`, `IncomeCreate`, `FixedIncomeCreate`. `ImportRowOut.status` adds `"CONFLICT"`. Export gains `wallets` and per-row `wallet_id`.
  - Routes: `GET/POST /wallets`, `PUT/DELETE /wallets/{wallet_id}`, `POST /operations/move`, `PUT /income/{income_id}/wallet`, `PUT /fixed-income/{investment_id}/wallet`; `WalletDep` on `GET /portfolio`, `/performance`, `/income`, `/income/monthly`, `/operations`, `/stock-events`, `/fixed-income`, and on `POST /imports/b3` + `/preview` (as the target bucket). A body `wallet_id` is checked with `get_wallet` before use. `PUT /operations/{id}` moves only when the body has `wallet_id` set (Pydantic `model_fields_set`), else keeps the bucket.
  - `api_error` adds `elsewhere: [{"wallet_id": k, "quantity": str(q)}]` for `BucketPositionError`.

- [ ] **Step 1: Write the failing tests**
```python
def test_wallet_crud_and_errors()           # 201, 409 WALLET_NAME_TAKEN, 422 INVALID_GOAL, 404 after delete
def test_each_read_endpoint_with_and_without_wallet()  # parametrize over the seven GET paths
def test_other_users_wallet_is_not_found_everywhere()  # ?wallet=, body wallet_id, move target, PUT .../wallet -> 404 WALLET_NOT_FOUND
def test_wallet_progress()                  # goal 1000, position worth 820 -> progress "82", left "180"
def test_wallet_progress_unknown_while_quote_missing()
def test_sale_error_says_where_the_shares_are()  # 422 INSUFFICIENT_POSITION with elsewhere [{wallet_id, quantity "60"}]
def test_import_conflict_row()
def test_tax_ignores_wallets()              # same /tax/{year} with rows spread across wallets
```
- [ ] **Step 2: Run** `pytest tests -q -k "wallet or api"` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -q && ruff check . && ruff format --check .` → PASS, then `npm --prefix web run gen:api` (regenerates `web/src/api/schema.d.ts`).
- [ ] **Step 5: Commit** — `Serve wallets and scope the pages by wallet`

---

### Task 7: Wallet selection and scoped queries (frontend)

**Files:**
- Create: `web/src/wallets/selection.ts`, `web/src/wallets/WalletSelect.tsx`
- Modify: `web/src/api/queries.ts`, `web/src/App.tsx`, `web/src/test/render.tsx` (helper to preselect a wallet), `web/src/api/errors.ts`
- Test: `web/src/wallets/WalletSelect.test.tsx`, `web/src/api/errors` tests if present

**Interfaces:**
- Consumes: Task 6 schema (`WalletOut`, `wallet` query param, `wallet_id` body fields).
- Produces:
  - `selection.ts` (external store like `privacy.ts`, key `investtrack.wallet`): `useSelectedWallet(): number | null` (null = Geral), `selectWallet(id: number | null): void`.
  - `queries.ts`: `useWallets()`, `useCreateWallet()`, `useUpdateWallet()`, `useDeleteWallet()`, `useMoveOperations()`, `useMoveIncome()`, `useMoveFixedIncome()`. Every scoped hook (`usePortfolio`, `useOperations`, `useIncomes`, `useMonthlyIncome`, `useStockEvents`, `useFixedIncome`, `usePerformance`) reads `useSelectedWallet()`, adds it to its query key and sends `query: { wallet }` when not null. Create hooks for operations, income and fixed income send `wallet_id: selected`; preview/import send `?wallet=` (the same `WalletDep`, as the target bucket). Tax hooks unchanged.
  - `WalletSelect` in the top bar after the brand: options `Geral` + wallets by id, plus "Gerenciar carteiras…" (opens the dialog of Task 8; until then a no-op prop). If the saved id isn't in `useWallets()` data, call `selectWallet(null)`.
  - `errors.ts`: messages for `WALLET_NOT_FOUND`, `WALLET_NAME_TAKEN`, `INVALID_GOAL`; `INSUFFICIENT_POSITION` (and the edit/delete variants) append "N estão na carteira X" from `elsewhere` when wallet names are available (pass a `walletName(id|null)` lookup; `null` → "Geral").

- [ ] **Step 1: Write the failing tests**
```ts
it('sends the selected wallet and keeps caches apart')   // select 3 -> GET /portfolio?wallet=3; back to Geral -> no param
it('falls back to Geral when the saved wallet is gone')  // localStorage 9, /wallets returns [] -> selection null
it('creates operations in the selected wallet')          // POST /operations body.wallet_id === 3
it('says where the missing shares are')                  // error message mentions "60 estão na carteira Aposentadoria"
```
- [ ] **Step 2: Run** `npm --prefix web test -- --run src/wallets` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test -- --run && npm --prefix web run typecheck && npm --prefix web run lint` → PASS.
- [ ] **Step 5: Commit** — `Pick a wallet in the top bar and scope every page by it`

---

### Task 8: Goals on screen and wallet management (frontend)

**Files:**
- Create: `web/src/wallets/WalletsCard.tsx`, `web/src/wallets/GoalCard.tsx`, `web/src/wallets/ManageWalletsDialog.tsx`, `web/src/wallets/progress.ts` (formatting: "até dez/2030 (49 meses)")
- Modify: `web/src/portfolio/PortfolioPage.tsx`, `web/src/App.tsx` (open the dialog from the select), `web/src/index.css`
- Test: `web/src/wallets/WalletsCard.test.tsx`, `web/src/wallets/ManageWalletsDialog.test.tsx`

**Interfaces:**
- Consumes: Task 7 hooks and selection.
- Produces:
  - Geral selected: `PortfolioPage` shows `WalletsCard` (each wallet: name, bar capped at 100%, `progress`%, "R$ X de Y · faltam R$ Z", "até mmm/aaaa (N meses)", tags "Meta atingida" / "Prazo vencido"; "sem meta" without goal; "atualizando…" when `current` is null; empty state inviting to create one). Clicking a row calls `selectWallet(id)`.
  - A wallet selected: `GoalCard` above the page (same facts, bigger) or a "Definir meta" button opening the dialog on that wallet. The Welcome screen shows for an empty wallet too, worded for the wallet.
  - `ManageWalletsDialog`: list, create, rename, goal amount + month (`<input type="month">`), delete with confirmation "As operações desta carteira vão para a Geral." (uses `useConfirm`); deleting the selected wallet selects Geral.

- [ ] **Step 1: Write the failing tests**
```ts
it('lists wallets with progress, time left and tags')
it('shows "atualizando" when the value is unknown')
it('selects a wallet when clicked')
it('creates a wallet with a goal')                 // POST /wallets {name, goal_amount, goal_month: '2030-12-01'}
it('deleting the selected wallet goes back to Geral')
```
- [ ] **Step 2: Run** `npm --prefix web test -- --run src/wallets` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test -- --run && npm --prefix web run typecheck && npm --prefix web run lint` → PASS.
- [ ] **Step 5: Commit** — `Show goal progress and manage wallets`

---

### Task 9: Forms, moving, import conflicts, Imposto note (frontend)

**Files:**
- Modify: `web/src/operations/OperationForm.tsx`, `web/src/operations/OperationsPage.tsx`, `web/src/operations/ImportDialog.tsx`, `web/src/income/IncomeForm.tsx`, `web/src/income/IncomeTable.tsx`, `web/src/fixed-income/FixedIncomeForm.tsx`, `web/src/fixed-income/InvestmentDialog.tsx`, `web/src/tax/TaxPage.tsx`
- Test: the matching `*.test.tsx` files

**Interfaces:**
- Consumes: Task 7 (`useSelectedWallet`, `useWallets`, move hooks).
- Produces:
  - Each create form and the import dialog: a read-only line "Carteira: <nome>" / "Carteira: Geral".
  - Operações: a "Carteira" column only under Geral; row checkboxes + "Mover para…" (select of Geral and wallets, excluding the current bucket when all selected rows share it) → `useMoveOperations`; selection clears after success.
  - Manual income row and fixed income dialog: "Mover para…" select → `useMoveIncome` / `useMoveFixedIncome`.
  - ImportDialog: `CONFLICT` rows in their own group with "Parte desta operação já está lançada; confira à mão."
  - TaxPage: with a wallet selected, a note "O imposto considera todas as carteiras."

- [ ] **Step 1: Write the failing tests**
```ts
it('shows where a new operation goes')
it('moves the checked operations')            // POST /operations/move {ids: [1, 2], wallet_id: 3}
it('shows the wallet column only under Geral')
it('lists conflict rows apart in the import preview')
it('tells that tax covers every wallet')
```
- [ ] **Step 2: Run** `npm --prefix web test -- --run` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test -- --run && npm --prefix web run typecheck && npm --prefix web run lint` → PASS.
- [ ] **Step 5: Commit** — `Enter, move and import rows per wallet`

---

### Task 10: Demo data and full verification

**Files:**
- Modify: `investtrack/demo.py` (optional: two wallets with goals, part of the demo rows in them)
- Test: none new

- [ ] **Step 1:** If `demo.py` builds a demo account, put part of it in "Aposentadoria" (goal) and "Viagem" (goal); keep the rest in Geral. Run `pytest tests -q -k demo` if such tests exist.
- [ ] **Step 2: Full suite** — `pytest -q`, `ruff check .`, `ruff format --check .`, `npm --prefix web test -- --run`, `npm --prefix web run lint`, `npm --prefix web run typecheck`. All pass.
- [ ] **Step 3: Postgres** — start a throwaway Postgres (Docker, as for 0007: `docker run --rm -d -p 55432:5432 -e POSTGRES_PASSWORD=pg postgres:17`), then `TEST_DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres pytest -q` (same URL form as `.github/workflows/ci.yml`). All pass; stop the container.
- [ ] **Step 4: Browser check** — run the app against a scratch copy of the DB, create two wallets, add a trade in each, switch the selector, check Geral = sum, the goal card, a move and a delete.
- [ ] **Step 5: Commit** — `Put the demo account in wallets` (if Step 1 changed anything).
