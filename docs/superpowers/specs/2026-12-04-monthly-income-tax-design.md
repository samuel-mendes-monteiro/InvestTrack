# Monthly income tax (IR) on stock-exchange sales — design

Date: 2026-12-04. Status: draft, waiting for approval.

## Intent

InvestTrack goes freemium (decision of 2026-12-04): everything that exists
today stays free, and a Pro plan (R$ 99/year) adds income tax. People pay
for tax: competitors (myProfit, Kinvo, Status Invest) put DARF and the
annual IRPF report in their paid plans.

This document covers the first piece: **for each month, how much income tax
is owed on the user's swing-trade sales on B3, the DARF to pay, and the
losses carried to later months.** The annual IRPF report comes later and is
built on this.

InvestTrack's advantage is exact numbers. When the app knows a number may be
off, it says so (see "Warnings") instead of showing it with confidence.

## Goals

- A monthly tax calculation for swing trade that matches the Receita
  Federal's rules.
- A page "Imposto de Renda" with the months of a year, each month's DARF,
  its due date, and a way to mark it as paid.
- A detail per month that explains every number: each sale, its group, the
  result, the losses used, the withheld tax (IRRF).

## Non-goals

- **Day trade.** InvestTrack does not support it (decided 2026-12-04). No
  broker is stored. See "Same-day buy and sell".
- The annual IRPF report — next project.
- Charging: the page launches as a free "Pro beta"; payments and plan checks
  come later.
- Late-payment penalties: an unpaid DARF past its due date shows as
  **vencido**; the user generates the corrected DARF in the Receita's Sicalc.
- Estimating fees: imported trades have no fees (the B3 statement doesn't
  have them) and stay at zero, with a warning (decided 2026-12-04).
- Fixed-income ETFs (Lei 13.043/2014, taxed at source with other rates):
  a ticker marked as such is left out and listed with a note.
- Options, futures, subscription rights, short selling, fixed income, cash
  from fraction auctions.

## Anti-goals

- Storing calculated tax. The trade history stays the single source of
  truth: editing an old trade fixes every later month. Only what the user
  tells the app is stored.
- A second average-price calculation that can disagree with the Carteira.

## The rules

Source: the Receita's "Perguntas e Respostas IRPF" (renda variável) and
IN RFB 1.585/2015. The builder checks borderline cases there and writes each
as a test with the source in a comment.

### Two groups

| Group | Assets | Rate | Exemption | Losses offset |
|---|---|---|---|---|
| Comum | STOCK, ETF, BDR | 15% | STOCK sales ≤ R$ 20,000 in the month: STOCK gains of that month are exempt | only Comum |
| FII | FII | 20% | none | only FII |

- The R$ 20,000 limit uses the total value of STOCK sales in the month
  (ETF, BDR and FII sales don't count). Above it, all STOCK gains of the
  month are taxed.
- An exempt month's STOCK losses still accumulate as Comum losses.
- Each month, per group: result − accumulated loss → if positive, × rate =
  tax; if negative, it is the new accumulated loss. Losses never expire.
- A unit ("…11" share certificate, ISIN "CDA") gets its own tax class UNIT
  (added 2026-12-05): Comum at 15%, no exemption, and its sales don't count
  for the R$ 20,000 limit. The Receita has no explicit answer for units;
  this is the conservative reading (the exemption is for "ações", and
  Cosit 145/2021 limits it to shares), so an error costs the user money,
  never a fine. The ticker guess makes every "…11" an FII, so the user
  corrects a unit per ticker in the month's detail.

### Withheld tax (IRRF, "dedo-duro")

The B3 statement doesn't have it, so the app computes it: 0.005% of each
sale's value, both groups. The month's IRRF is deducted from that month's
tax; what can't be deducted carries to later months of the same year. The
builder verifies the "retention ≤ R$ 1,00 is not withheld" rule and the year
boundary in the Perguntas e Respostas and tests them. Brokers withhold per
trading note, which the app doesn't have: the "≤ R$ 1,00" rule is applied
per day, and the page labels the IRRF as estimated. *(My call.)*

### The DARF

- Month's DARF = Comum tax + FII tax − IRRF.
- Code 6015, due on the last business day of the following month (no
  weekend, no national holiday). The project has no holiday calendar (CDI
  business days come from the published series, past only), so the builder
  adds a list of national holidays.
- Below R$ 10.00 it isn't paid: the amount is added to the next month's
  DARF, until the sum reaches R$ 10.00.

### Same-day buy and sell

Without a broker the app can't tell a day trade from a swing trade made at
two brokers. A month with a buy and a sell of the same ticker on the same
day is **calculated as swing**, with trades in the order the Carteira
already uses (date, then order of entry; nothing changes in the core loop),
and a warning: "Este mês tem compra e venda
do mesmo ativo no mesmo dia. Se foi day trade, o InvestTrack não calcula
esse imposto."

## Approach

`calculate_position` keeps its rules and its `Position` result and also
produces the list of realized sales (date, ticker, quantity, sale value,
cost, fees, result), from the same loop, so the Carteira and the tax can
never disagree. A new pure module `investtrack/core/tax.py` takes those
sales, the asset type of each ticker and the user's opening losses, and
returns every number of the page and of each month's detail.

Rejected: a separate replay just for tax (two average prices), and storing
the computed tax (against the single source of truth).

## Design

### Data — migration `0006`

- `tax_settings` (per user): a start month and the accumulated loss per
  group (Comum, FII) at that start. Months before it are not calculated and
  show "antes do início"; trades before it still build the average price.
  Default: the month of the first sale, losses zero. The opening state has
  only losses: unused IRRF and DARF under R$ 10 start at zero. *(My call.)*
- `darf_payments` (per user): month → paid on (date). Only a mark; the
  amount is always recalculated. If it changes after being marked paid (an
  old trade was edited), the page shows "pago R$ X, recalculado R$ Y" as a
  warning only. The calculation never reads the paid marks: carry-overs
  always use the recalculated amounts. *(My call.)*
- Asset-type override (per user): assets are shared and the first trade
  of a ticker sets its type, guessed from the ticker ("…11" → FII, though it
  may be an ETF or unit). Since the type now decides the rate, each user can
  correct it, and the correction applies on every page for that user
  (Carteira allocation included). It does **not** reach the corporate-event
  code (`StoredEvents.events_for`), which keeps using the shared type, so a
  correction never changes quantities or average prices. "ETF de renda fixa"
  is an override value only, not a new `AssetType`. *(My call.)*
- The data download in Perfil includes these three; account deletion removes
  them.

### Warnings on the page

- Same-day buy and sell (above).
- A month with imported sales or buys without fees: "Operações importadas
  da B3 vêm sem taxas, por isso o lucro pode estar um pouco acima do real.
  Edite as taxas da operação para o valor exato."
- No "guessed type" warning (assets have no confirmed flag). Instead the
  month's detail shows the type of every ticker sold, with a link to correct
  it. *(My call.)*
- A month whose recalculated DARF differs from what was marked paid.
- Footer: the numbers are informative and don't replace an accountant (same
  wording as the legal page).

### API

- `GET /tax/{year}` — the 12 months with totals, DARF, due date, status
  (sem imposto / a pagar / pago / vencido / acumulado para o mês seguinte),
  warnings, accumulated losses at the end of the year.
- `GET /tax/{year}/{month}` — the detail: each sale with its group and
  result, and the step-by-step of each group.
- `PUT /tax/settings`; `PUT|DELETE /tax/darf/{year}-{month}` (mark/unmark
  paid); the asset-type override endpoint.

### Page "Imposto de Renda"

Route `/imposto`, a navbar item after Proventos, same cards and visual
language as the other pages.

```
2026 ▾                     Prejuízo a compensar: Comum R$ 1.200 · FII R$ 300
Mês  Vendas ações  Comum     FII      DARF       Vence
Jan  R$ 12.400     isento    R$ 80    R$ 16,00   27/02  [pago ✓]
Fev  R$ 31.000     R$ 2.100  —        R$ 314,85  31/03  [marcar pago]
Mar  —             —         —        —
```

Clicking a month opens its detail. The opening losses and start month are
edited in a small dialog on the page.

## Testing

- Every existing test passes unchanged (the realized-sales list is new
  output; no existing number changes).
- `core/tax.py`: one hand-computed case per rule, citing its source; plus
  carry-overs (loss, IRRF, DARF under R$ 10), the year boundary, a start
  month with opening losses, fees zero and non-zero, a stock event between
  buy and sell.
- API and page tests as the project does today.

## Left to the builder

- Names, and the exact shape and exposure of the realized-sale type.
- The holiday list.
- Order of work, as long as the core and its tests come first.
