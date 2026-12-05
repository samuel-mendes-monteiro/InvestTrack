# Goal wallets (carteiras por objetivo) — design

Date: 2026-12-05. Status: draft, waiting for approval.

## Intent

The user splits their investments into wallets (carteiras), each with a
purpose — retirement, emergency reserve, a trip — and optionally a goal
(amount and deadline), and sees how far each wallet is from its goal and
how much time is left.

A wallet is a *context* for the whole app, not a label: a selector at the
top picks a wallet, and every page (Carteira, Patrimônio, Rentabilidade,
Proventos, Operações) shows only that wallet. **Geral** is both the
default place where things live and the view of everything: what is
entered with Geral selected stays in Geral, and selecting Geral shows the
total of all wallets — the app as it is today, plus the list of wallets
with their progress.

This is one of the Pro items (unlimited goal wallets, see the monetization
plan). The paywall itself is a separate task.

## Goals

- A wallet selector in the top bar: `Geral` and each wallet.
- With a wallet selected, every page computes from that wallet's
  operations, fixed income and manual income only — the same calculations
  as today, on a filtered set.
- With Geral selected, every page shows everything (all wallets plus what
  lives in Geral itself).
- New operations, fixed income, manual income and B3 imports go to the
  selected wallet; with Geral selected, they stay in Geral. Forms never
  ask for the wallet.
- A goal per wallet (optional): target amount and deadline (month).
- Goal progress: current value against the goal, how much is left, and
  how many months until the deadline.
- Move existing operations (one or many) and fixed income between Geral
  and the wallets.
- Create, rename, set the goal of, and delete wallets.

## Non-goals

- Splitting one operation between wallets. To put 60 BOVA11 in one wallet
  and 40 in another, the user enters two trades.
- Any "will I make it" judgement: no needed monthly contribution, no
  pace of past contributions, no "no ritmo / abaixo do ritmo" status, no
  return projection. (User's decision: the goal is only the amount and
  the deadline.)
- A goal for Geral (this version). *(Designer's call.)*
- Per-wallet income tax. Tax is per CPF; the Imposto page ignores the
  selector.
- The plan limit on the number of wallets (how many the free plan gets is
  undecided) and any payment check.
- PDF reports.

## Anti-goals

- **Anything that reads as investment advice** (CVM): no "aporte em X",
  no suggested allocation, no suggested assets, no suggested
  contribution.
- Geral and the sum of its own holdings plus the wallets disagreeing, in
  quantity or in value.
- Stored computed values. Wallet positions and progress are always
  recomputed from operations, like everything else.
- An import that silently doubles a position the user split by hand.

## Constraints

- Layers api → storage → sources → core (`tests/test_architecture.py`).
  `core` never learns what a wallet is: it receives filtered lists, or
  lists grouped by an opaque key.
- Decimal everywhere; stable error codes translated in the frontend; tests
  never touch the network; the frontend only talks HTTP.
- Migration `0008`, tested on SQLite and on Postgres (`TEST_DATABASE_URL`).
- No day trade (unchanged).

## Approaches

Building it, considered:

- **A. Optional `wallet` query parameter on the existing endpoints**
  (`GET /api/portfolio?wallet=3`). Absent = Geral (everything). The
  repository filters rows by wallet before calling the same `core`
  functions. **Picked**: smallest change, `core` stays untouched, each
  endpoint gets a "with and without wallet" test.
- B. Nested routes (`/api/wallets/3/portfolio`, …): explicit, but
  duplicates every route and doubles the OpenAPI surface.
- C. "Active wallet" stored server-side in the session: no frontend
  change, but hidden state — two tabs fight, caches of one wallet show in
  the other.

How a holding enters a wallet, considered: whole ticker; percentage per
ticker; per operation. **Picked per operation**, refined by the user into
the selector model: whatever is entered with a wallet selected belongs to
it. Fixed income belongs whole (each investment is one row).

What Geral is, considered: (A) Geral holds its own operations *and* shows
the total of everything; (B) Geral is one more wallet showing only its
own, with a separate "Todas" view. **Picked A.**

How "will I make it" is answered, considered: needed contribution only;
needed vs. actual pace; projection with a typed return rate. Needed vs.
pace was picked first, then **dropped by the user**: the goal shows only
progress against the amount and the deadline.

## The model

A **wallet** belongs to a user and has a name (1–40 chars, unique per user
case-insensitively, and never "Geral"), and optionally a goal:
`goal_amount` (> 0) and `goal_date` (a month, stored as its 1st). Both or
neither.

Every operation, fixed income investment and manual income row has
`wallet_id`: a wallet, or **NULL = Geral**. Geral is not a row; it needs
no creation, can't be renamed or deleted, and all existing data is
already in it.

So there are two different things called "Geral", and the code keeps them
apart:

- **Geral's own holdings** (`wallet_id IS NULL`): a bucket like any
  wallet, used for validation and for moves.
- **The Geral view** (no `wallet` parameter): no filter, everything.

Code name: `Wallet` / table `wallets` / column `wallet_id`, because
"portfolio" already names the Carteira page and `core/portfolio.py`. On
screen it is always "carteira".

### What follows the selector

| Page | A wallet selected | Geral selected |
|------|-------------------|----------------|
| Carteira | that wallet's positions, average price, result, realized profit, income, fixed income; goal card on top | today's page + the wallets card |
| Patrimônio | that wallet's net worth history | everything |
| Rentabilidade | that wallet's TWR against CDI and Ibovespa | everything |
| Proventos | income from that wallet's quantities + its manual entries | everything |
| Operações | that wallet's operations and stock events | everything, with a "Carteira" column |
| Imposto | **unchanged** — all wallets; a one-line note says so | unchanged |
| Perfil / export | unchanged; the export carries `wallet` on each row and the list of wallets | |

Average price and realized profit inside a wallet are computed from that
wallet's own operations. They are a management view; the tax keeps using
the average over everything, as the Receita requires.

### Selling and validation

A sale belongs to a bucket (a wallet, or Geral's own) and cannot exceed
what *that bucket* holds of the ticker on that day. With Geral selected
the bucket is Geral's own holdings, not the total: with 40 ITSA4 in
Geral and 60 in Aposentadoria, selling 100 from Geral is refused with
`INSUFFICIENT_POSITION`, and the error's detail carries how much each
bucket holds so the message can say "60 estão na Aposentadoria".

Every check that today runs on a ticker's operations (add, update,
delete, import, manual income needing a position) runs on that ticker's
operations **within the bucket**. Since every bucket is valid, the total
is valid too.

### Stock events

The total is the truth: B3 applies the event, with floor rounding, to the
CPF's total. Rounding each bucket separately would lose shares (15 and 7
shares after a 10% bonus give 16 + 7 = 23, while 22 give 24), and that
24th share could never be sold from anywhere. So the buckets **share out
the total's new quantity**: each bucket gets the floor of its exact
quantity (quantity × multiplier), and the shares left over go one at a
time to the buckets with the largest fractional parts (ties: Geral's own
first, then the oldest wallet). In the example: 16.5 → 16, 7.7 → 7, one
share left → the 7.7 bucket: 16 + 8 = 24. The buckets always add up to
the total. *(Designer's call.)* Each bucket's average price follows
`apply_stock_event`'s cost rule on its own quantity. Bonus costs stay per
user (they are per event, not per wallet).

Because of this, a bucket's quantity after an event depends on the other
buckets' quantities: the per-bucket position calculation in `core` takes
all of a ticker's operations grouped by bucket (opaque keys), not one
bucket alone.

### Income

Computed income (from B3 events) of a wallet uses that wallet's quantity
on the record date. Manual income rows have a bucket; adding one checks
the position in that bucket.

### B3 import

The import goes to the selected bucket (a wallet, or Geral's own).
Position checks of the new rows run within that bucket.

Duplicate detection looks at **all** the user's operations, in every
bucket, and matches by **sum**:

- rows are grouped by (date, type, ticker, price);
- for each statement row, in order: if the existing quantity of its group
  not yet matched covers the row's quantity, the row is `DUPLICATE` and
  that quantity is used up; if it covers part of it, the row is
  `CONFLICT` (new status: "parte desta operação já está lançada") and the
  rest of the group is used up; if nothing is left, the row is `NEW`;
- `CONFLICT` rows are never imported; the preview lists them so the user
  fixes them by hand.

A statement "compra 100" against 60 in Aposentadoria + 40 in Viagem is
`DUPLICATE`; against only the 60, it is `CONFLICT`. When quantities are
equal one to one, this gives today's result.

### Moving between buckets

- An operation's bucket is a field of the operation: `PUT
  /operations/{id}` carries `wallet_id` (null = Geral).
- Bulk: `POST /operations/move` with `{ids, wallet_id}`, all in one
  transaction. Both the source and the target buckets must stay valid
  (moving a buy out may leave a later sale in the source without shares):
  otherwise 422 `INSUFFICIENT_POSITION` naming the ticker, nothing moved.
- Manual income rows of a ticker move with its operations when every
  operation of that ticker in the source bucket is moved; otherwise they
  stay, and can be moved from Proventos (`PUT /income/{id}/wallet`),
  checked like an operation. *(Designer's call.)*
- A fixed income investment: `PUT /fixed-income/{id}/wallet`.
- On the Operações page: row checkboxes and "Mover para…" (Geral and the
  wallets); the existing ticker filter helps select one ticker's history.

### Deleting a wallet

Deleting a wallet moves everything in it to Geral's own holdings, then
deletes it, after a confirmation that says so. Merging two valid buckets
never breaks a position, so it can't fail. *(Designer's call.)*

## Goal progress

For a wallet with a goal, on today:

- **current** = value of its open positions at the current quote + net
  value of its active fixed income (the same number as the Patrimônio
  hero, filtered). Unknown (null) when a quote or a fixed income value is
  unknown, as today.
- **left** = max(goal − current, 0).
- **progress** = current / goal, in %, capped at 100 for the bar (the
  number itself may pass 100).
- **months left** = months from the current month to the goal month,
  counting both (goal dez/2027 seen in dez/2026 = 13; seen in dez/2027
  = 1); 0 once the goal month has passed.
- Two plain facts the screen can show as a tag: **reached** (current ≥
  goal) and **past deadline** (goal month passed, not reached). Nothing
  else is judged.

A small pure function in `core` (new `core/goals.py`) computes these from
current, goal and today.

## Data — migration `0008`

- `wallets`: `id`, `user_id` (FK users, cascade, indexed), `name`
  String(40), `goal_amount` SafeDecimal null, `goal_date` Date null,
  `created_at`.
- `wallet_id` (FK wallets, nullable, indexed) on `operations`,
  `fixed_income`, `incomes`. NULL = Geral.
- No backfill: every existing row is in Geral. `adopt_legacy_data` is
  unchanged.
- A wallet's `user_id` must match the row's `user_id`: the application
  checks it (another user's wallet is `WALLET_NOT_FOUND`).
- Downgrade drops the columns and the table.
- Tested: upgrade from 0007 with existing data (rows stay, in Geral),
  downgrade; on SQLite and Postgres.

## API

- `GET /api/wallets` → list, each with id, name, goal and progress
  (current, left, progress, months left, reached, past deadline). What the Geral page
  draws. Ordered by creation.
- `POST /api/wallets`, `PUT /api/wallets/{id}` (name, goal),
  `DELETE /api/wallets/{id}` (moves its content to Geral).
- `wallet` query parameter (optional int) on: `GET /portfolio`,
  `GET /performance`, `GET /income`, `GET /income/monthly`,
  `GET /operations`, `GET /stock-events`, `GET /fixed-income`. Absent =
  everything.
- `wallet_id` (optional, null = Geral) in the body of `POST /operations`,
  `POST /fixed-income`, `POST /income`; in `PUT /operations/{id}`
  (present, null = Geral). The B3 import and preview take the target as
  the same `wallet` query parameter (absent = Geral), since the body is
  the file.
- `wallet_id` returned on operations, fixed income and income rows.
- Import rows gain the status `CONFLICT`.
- Errors: `WALLET_NOT_FOUND` (404, also for another user's wallet),
  `WALLET_NAME_TAKEN` (409, also for "Geral"), `INVALID_GOAL` (422:
  amount without date or the reverse, amount ≤ 0). Translated in the
  frontend.

## Screens

**Top bar:** a select after the brand: `Geral` and the wallets, plus
"Gerenciar carteiras…". The choice is kept in localStorage per browser;
a wallet that no longer exists falls back to Geral. Every query key gets
the wallet id, so switching never mixes caches.

**Carteira page, Geral selected:** today's page, plus a "Carteiras" card
listing each wallet:

```
Aposentadoria  ████████░░  82%  R$ 82 mil de 100 mil · faltam R$ 18 mil
                                até dez/2030 (49 meses)
Viagem         ███░░░░░░░  30%  R$ 3 mil de 10 mil · faltam R$ 7 mil
                                até jul/2027 (8 meses)
Reserva                         R$ 40 mil · sem meta
```

Clicking a wallet selects it. With no wallets yet, the card is a short
invitation to create one.

**Carteira page, a wallet selected:** a goal card on top (the same line,
bigger), or "Definir meta" if it has none; then
today's page, filtered.

**Manage wallets:** a dialog with the list, rename, goal (amount + month),
create, delete (with the "vai para a Geral" confirmation).

**Forms** (operation, fixed income, manual income, import): a read-only
line saying where it goes ("Carteira: Viagem" or "Carteira: Geral").

**Operações:** row checkboxes and "Mover para…". The "Carteira" column
shows only under Geral.

**Import preview:** `CONFLICT` rows shown apart, with the explanation.

**Imposto:** with a wallet selected, a note: "O imposto considera todas
as carteiras."

## Testing

- `core/goals.py`: left and progress (below, at, above the goal; unknown
  current), months-left edges (same month, goal month passed), reached and
  past-deadline flags.
- `core` stock-event share-out: leftovers go to the largest fractions,
  ties to the first key, buckets always add up to the total.
- `core/statement_import.py`: sum matching across buckets (exact, split,
  partial → CONFLICT, nothing → NEW), today's one-to-one cases unchanged.
- Repository: per-bucket sale validation (Geral's own vs. a wallet); moves
  that break the source or the target are refused atomically; deleting a
  wallet moves its content to Geral; the no-filter view = everything.
- API: each filtered endpoint with and without `wallet`; another user's
  wallet → 404; wallet CRUD and its errors; the `INSUFFICIENT_POSITION`
  detail per bucket.
- Migration 0008: upgrade with data (rows land in Geral), downgrade; on
  Postgres via `TEST_DATABASE_URL`.
- Frontend (Vitest): selector switches the query keys; forms show where
  things go; the wallets card renders progress; move dialog; import
  conflicts; error codes translated.

## Left to the builder

- Exact layout and styling of the selector, goal card and wallets card.
- How the existing frontend hooks receive the wallet (a context provider
  reading localStorage is the expected shape).
- Query structure in the repository (a wallet filter argument on the
  existing functions is the expected shape; mind the two meanings of
  "Geral" above — "no filter" vs. "`wallet_id IS NULL`").
- The demo account (`demo.py`): putting part of it in a couple of wallets
  with goals is welcome, not required.
