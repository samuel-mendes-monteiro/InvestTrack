# Annual IRPF report — design

Date: 2026-12-05. Status: draft, waiting for approval.

## Intent

InvestTrack is going freemium. Pro (R$ 99/year) adds income tax; monthly
IR/DARF is done (see `2026-12-04-monthly-income-tax-design.md`). This is the
second Pro piece: **everything the user needs to fill the Receita Federal's
annual declaration (IRPF 2027, base year 2026) from their InvestTrack data**,
so they can open the Receita's program next to InvestTrack and copy field by
field.

Same promise as the monthly tax: exact numbers, and when the app knows a
number may be off, it says so instead of showing it with confidence.

## Goals

- A tab "Declaração anual" inside `/imposto`, with the same year selector,
  showing four sections the way the Receita's program asks for them:
  Bens e Direitos, Rendimentos Isentos, Rendimentos Sujeitos à Tributação
  Exclusiva, Renda Variável.
- Every value has a copy button; each asset's "Discriminação" comes written.
- The CNPJ of each asset and each paying source, fetched from B3, correctable
  by the user.

## Non-goals

- **Day trade.** Not supported by the app (decided 2026-12-04). Never.
- Dividends declared but not paid on 31/12 (Bens e Direitos 99-07). Later.
- Lei 15.270/2025 (10% IRRF on dividends over R$ 50,000 a month from one
  company, from 2026; IRPFM for income over R$ 600,000/year). The app does
  not compute them. A month where one CNPJ paid the user more than
  R$ 50,000 shows a warning.
- BDR dividends (taxed abroad / carnê-leão) and ETF distributions: listed
  under a "revisar" note, not placed in a declaration line.
- PDF export (a separate Pro item).
- Broker/custodian: the app doesn't store it; the Discriminação leaves it for
  the user to add, with a note.
- Payments and plan checks: the tab launches as "Pro beta", free, like the
  monthly page.

## Anti-goals

- **Asking for a CNPJ when adding an operation or a fixed-income
  investment** (user, 2026-12-05). Adding stays exactly as it is today; the
  CNPJ only appears inside the declaration.
- Storing any calculated number. The trade history stays the single source
  of truth; only what the user types (CNPJ corrections) and the CNPJ that
  came from B3 are stored.
- A second calculation of position, income or monthly tax that can disagree
  with the Carteira, Proventos, Renda Fixa or the monthly page.

## Constraints

- **The IRPF 2027 program and its code tables don't exist yet** (the Receita
  publishes them around February 2027). Codes are taken from the IRPF 2026
  program / "Perguntas e Respostas IRPF 2026", kept in one table, each with
  its source, and the page says: "Códigos da declaração de 2026; confira
  quando a Receita publicar o programa de 2027." Updating them later is a
  one-table change.
- B3 has no official API (see `sources/b3.py`). The CNPJ lookup uses the
  JSON endpoints B3's own site calls; tests never hit the network.
- **Alphanumeric CNPJ** (IN RFB 2.229/2024, new CNPJs from July 2026): CNPJ
  validation accepts letters in the first 12 positions, with the new
  check-digit rule.
- Income history from B3 is about 12 months deep; events are kept forever
  once synced, but a ticker first synced in 2027 may miss early-2026 income.

## Approaches

Chosen by the user on 2026-12-05: **A**.

- **A — one pure calculation, one endpoint.** A new pure module
  `investtrack/core/irpf.py` builds the four sections from what already
  exists; `GET /tax/{year}/declaration` fetches missing CNPJs from B3 (short
  timeout) and returns everything. Same shape as the monthly page; numbers
  coherent with each other. Cost: the first opening can take a few seconds.
- B — one endpoint per section. Partial failures isolated, but four
  recalculations of the portfolio and more loading code, for little gain.
- C — fetch CNPJs in the background after import/creation. Always fast, but
  the project has no task queue; too much infrastructure for this.

CNPJ source (user, 2026-12-05): **fetched from B3 and correctable by the
user**. Fixed income has no B3 source: the user types the bank's CNPJ, inside
the declaration only.

## The sections

All money is Decimal, unrounded in the core, rounded only for display (same
as `core/tax.py`). Year `Y` is the base year.

### Bens e Direitos

One item per ticker held on 31/12/(Y−1) **or** 31/12/Y. A position sold out
during Y appears with its previous value filled and the current one zero
(Receita rule for assets disposed of during the year).

- Situação em 31/12 = quantity × average price at the end of that day: the
  same `calculate_position` (operations dated ≤ that day, stock events with
  record date ≤ that day; events apply at the end of their record date). Cost
  includes purchase fees, as in the Carteira.
- Group/code by tax class (to confirm against the IRPF 2026 program, see
  Constraints):

  | Tax class | Group-code |
  |---|---|
  | STOCK, UNIT | 03-01 Ações |
  | FII | 07-03 Fundos de Investimento Imobiliário |
  | ETF | 07-09 Demais Fundos de Índice (ETF) |
  | FIXED_INCOME_ETF | 07-08 Fundos de Índice de Renda Fixa |
  | BDR | 04-04 Ativos negociados em bolsa no Brasil |

- Discriminação, pre-written, e.g. "200 ações PETR4 — PETROLEO BRASILEIRO
  S.A. PETROBRAS. Custo médio R$ 30,25." (wording left to the builder;
  quantity and average price are at 31/12/Y, or the sale noted for a
  position sold out).
- CNPJ: user correction, else the one from B3, else "não encontrado".

**Fixed income** (CDB, LCI, LCA): one item per investment alive on either
date.

- CDB → 04-02 Títulos sujeitos à tributação; LCI/LCA → 04-03 Títulos
  isentos.
- Situação em 31/12 = **gross value on that day** (`value_on`, the number
  the bank's informe shows), zero if not yet started or fully redeemed.
  IPCA-indexed values that are still estimates get the existing estimate
  note.
- CNPJ: the bank's, typed by the user (`[informar]`).

### Rendimentos Isentos e Não Tributáveis

Grouped by paying source (CNPJ; tickers of one company — ON and PN — add up
when they share a CNPJ; without a CNPJ, one line per ticker). Income counts
by **payment date** in Y. Computed income (B3 events) and manual entries
both count, as on Proventos.

- 09 Lucros e dividendos: DIVIDEND income of STOCK/UNIT tickers.
- 26 Outros (description "Rendimentos de FII"): DISTRIBUTION income of FII
  tickers. *(Code to confirm; sources disagree between 26 and 99.)*
- 12 Rendimentos de LCI/LCA: per bank, the gain of each LCI/LCA redemption
  (full or partial) in Y: amount redeemed − principal of what was redeemed
  (the same numbers `partial_valuations` / `value_on` give).
- 18 Incorporação de reservas ao capital / bonificações em ações: per CNPJ,
  bonus shares received in Y (record date in Y) × their attributed cost
  (`StockEvent.unit_cost`), only where the cost is known (> 0).
- 20 Ganhos líquidos em operações no mercado à vista de ações até
  R$ 20.000 no mês: the sum, over months of Y, of the stock result of months
  where `TaxMonth.stock_exempt` and the stock result is positive (exactly
  what `monthly_tax` removed from the Comum result).

### Rendimentos Sujeitos à Tributação Exclusiva/Definitiva

- 10 Juros sobre capital próprio: per CNPJ, JCP paid in Y, **net** of the
  15% withheld (what the broker's informe shows).
- 06 Rendimentos de aplicações financeiras: per bank, CDB redemptions in Y,
  gain net of IOF and IR (what the bank's informe shows).

### Renda Variável

The month table of Y, one row per month, in the fields the program asks
(the program computes its own carry-overs; the user types the inputs):

- Operações comuns, "Mercado à vista – ações": `comum.result` (exempt stock
  gains already out; they go in Isentos 20).
- FII: `fii.result`.
- IR fonte (Lei 11.033/2004) no mês: `irrf`.
- Imposto pago: the DARF amount the user marked paid in that month (from
  `darf_payments`), blank when not marked.
- January also shows the loss carried from before Y per group (what the
  program asks as "resultado negativo até o mês anterior").

Taken from `monthly_tax(..., until=31/12/Y)`. The program has two screens
(Operações comuns and FII), each with its own IR fonte and Imposto pago, while
the app has one IRRF and one DARF per month. They are split per group *(my
call)*, so the two always add up to the monthly page:

- IRRF: in proportion to each group's sale value in the month (IRRF is a
  percentage of sale value, so this is exact except for the R$ 1,00 per-day
  rule, which applies to the total).
- Imposto pago: in proportion to each group's tax in that month; a carried
  amount under R$ 10 follows the same proportion. The page says how the split
  was made.

**Months before the calculation's start** (`TaxSettings.start_month`, or the
first sale): left blank, marked "antes do início do cálculo", with a warning
and a link to the opening dialog. January's carried loss is then the opening
loss shown on the start month; code 20 sums only calculated months. Nothing is
recalculated outside `monthly_tax` *(my call)*.

## Year and partial years

Any year from the first year with an operation or a fixed-income investment to the current one. The current year
(until 31/12) is a preview: values "até hoje", with a banner saying so.

## Warnings

On the tab, in addition to the monthly page's warnings for the year's months:

- A paying source or asset without CNPJ.
- Income possibly missing: a ticker held at some point in Y whose B3
  history may not reach back to its first holding in Y: its first sync
  (`event_sync.first_synced_at`, new) minus 12 months is after that date.
  *(My call; errs toward warning.)*
- A month where one CNPJ paid more than R$ 50,000 in dividends (Lei
  15.270/2025, not computed).
- BDR/ETF income present (not placed; "revisar").
- Codes are from the 2026 program (see Constraints).
- Footer: informative, doesn't replace an accountant (legal page wording).

## Data — migration `0007`

- `assets.cnpj` (nullable) and `assets.cnpj_checked_on` (date of the last
  B3 attempt; shared, like the asset). A lookup that fails is retried at
  most once a day.
- `cnpj_overrides` (user_id, ticker, cnpj): the user's correction, per user,
  like `asset_type_overrides`.
- `fixed_income.issuer_cnpj` (nullable): the bank's CNPJ.
- `event_sync.first_synced_at`: when a ticker's events were first fetched
  (backfilled from `synced_at`, which can only make the window look shorter,
  so existing tickers err toward the warning).
- The Perfil data download includes the overrides and issuer CNPJs; account
  deletion removes them.

The asset's company/fund name, when B3 returns it with the CNPJ and
`assets.name` is empty, fills `assets.name` (used in the Discriminação).

## CNPJ lookup

A new method in `sources/b3.py` (only file that knows B3's URLs): companies
through the company search endpoint (`GetInitialCompanies`, which returns
`cnpj` and `companyName`, checked 2026-12-05 with PETR), funds through the
funds endpoint that returns the fund's CNPJ (builder confirms which). The
storage layer wraps it like `StoredEvents`: cached in `assets`, injected into
the API, a static fake in tests. The declaration endpoint looks up only
tickers without a CNPJ and not checked today, with a short timeout; a
failure never fails the declaration.

## API

- `GET /tax/{year}/declaration` — the four sections, warnings, and whether
  the year is partial.
- `PUT /tax/cnpj/{ticker}` / `DELETE /tax/cnpj/{ticker}` — the user's CNPJ
  correction (404 for a ticker never traded, 422 for an invalid CNPJ).
- The bank CNPJ of a fixed-income investment: through an endpoint chosen by
  the builder (a field on the existing update, or its own route), never
  required by the add form.

## Page

```
[ Mensal | Declaração anual ]                          2026 ▾
Prévia: valores até hoje (05/12/2026).        Códigos da declaração de 2026…

▸ Bens e Direitos (12)
  03-01 Ações · PETR4 · CNPJ 33.000.167/0001-01 [editar]
    Discriminação: 200 ações PETR4 — PETROBRAS. Custo médio R$ 30,25   [copiar]
    31/12/2025  R$ 3.025,00 [copiar]     31/12/2026  R$ 6.050,00 [copiar]
  04-02 CDB · CDB Banco X · CNPJ — [informar]
▸ Rendimentos Isentos       09 · 26 · 12 · 18 · 20 (one line per source)
▸ Tributação Exclusiva      10 · 06
▸ Renda Variável            Jan…Dez: Comum, FII, IRRF, imposto pago
```

Same cards and visual language as the monthly tab. Copy buttons copy the
plain number in Brazilian format ("6050,00"), even with values hidden by the
privacy toggle.

## Testing

- Every existing test passes unchanged.
- `core/irpf.py`: one hand-computed case per rule, citing its Receita source
  in a comment (like `tests/test_tax.py`): position on both dates (incl. a
  sold-out position and a split), each code mapping, income aggregation by
  CNPJ and by payment date, JCP net, LCI/LCA and CDB redemption gains
  (full and partial), bonus at attributed cost, exempt stock gains (an exempt
  month with a gain, one with a loss, a non-exempt month), the Renda
  Variável rows, the R$ 50,000 warning.
- CNPJ validation, numeric and alphanumeric.
- B3 parsing from recorded JSON; storage cache and once-a-day retry; API and
  page tests as the project does today.

## Left to the builder

- Names, exact response shapes, the Discriminação wording.
- The funds CNPJ endpoint at B3.
- Confirming each code in the IRPF 2026 program / Perguntas e Respostas and
  citing it.
- The fixed-income CNPJ endpoint shape.
- Order of work, as long as the core and its tests come first.
