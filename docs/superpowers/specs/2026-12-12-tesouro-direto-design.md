# Tesouro Direto — design

Date: 2026-12-12. Status: approved in conversation (approach and design).

## Intent

Users hold Tesouro Direto titles and the site has no place for them, so
their net worth, return and annual declaration leave that money out.
CDB, LCI and LCA already exist, but they are valued by a formula on the
contracted rate. A Tesouro title is different: it is marked to market (its
price moves every day with interest rates), the Selic one follows the
Selic, not the CDI, and B3 charges a custody fee. Registering a Tesouro
IPCA+ as a "CDB IPCA+" gives a wrong number.

The Tesouro publishes every title's daily price for free, so the app can
show what the title is really worth today: what the Tesouro would pay to
buy it back.

## Goals

- In the Renda fixa screen, a new kind: **Tesouro Direto**. The user picks
  the title from a list (Tesouro Selic, Prefixado, Prefixado com Juros
  Semestrais, IPCA+, IPCA+ com Juros Semestrais, Renda+, Educa+, each with
  its maturity), and types the purchase date, the quantity (fractional,
  0.01 steps) and the unit price paid. The price is pre-filled with that
  day's purchase price from the Tesouro's file and stays editable.
- **Value each day** = quantity × that day's *PU Venda* (the buy-back
  price). On a day with no price (weekend, holiday, today before the file
  is updated) the last published price is used.
- **The value at maturity, if held,** is shown as secondary information,
  from the rate paid (the *taxa* of the purchase day, or derived from the
  price paid).
- **Taxes on the net value**, as with the CDB: IOF if redeemed within 30
  days, regressive income tax on the gain by days held, and B3's custody
  fee of 0.20% a year on the value. The Tesouro Selic is exempt from
  custody on the part up to R$ 10,000 (the user's total in Tesouro Selic).
- **Partial redemptions by quantity**, at that day's buy-back price
  (editable). Each purchase is its own investment with its own start date,
  so each has its own income tax bracket.
- **At maturity** the title is redeemed automatically at the maturity
  price.
- **Semiannual coupons** (Prefixado and IPCA+ com Juros Semestrais) show in
  Proventos, net of their income tax (withheld at source, bracket by days
  since the purchase).
- Tesouro joins everything fixed income already joins: Carteira,
  Patrimônio (money in = applied − redeemed), Rentabilidade (TWR), goal
  wallets (it lives in one bucket, can be moved) and the annual
  declaration (Bens e Direitos, and the income taxed at source).
- The demo account gets a Tesouro title; README and
  `docs/calculation-rules.md` describe the rules.

## Non-goals

- Debêntures, CRI, CRA and other private fixed income (user's decision:
  only Tesouro).
- Importing Tesouro from a B3 statement. Entry is by hand, as for the CDB.
- The payout phase of Renda+ and Educa+ (monthly installments after the
  conversion date). No title is paying yet in 2026; they are valued by
  price until then.
- Any monthly DARF for Tesouro: its tax is withheld at source.

## Anti-goals

- **Anything that reads as investment advice** (CVM): no "which title to
  buy", no comparison of rates as a recommendation, no simulator.
- Showing a total as right while it isn't: while the Tesouro prices are
  still downloading, the same rule as the CDI applies (the total is shown
  as unknown, "—", with the syncing notice).

## Constraints

- Source: Tesouro Transparente's open CSV
  `PrecoTaxaTesouroDireto.csv` (semicolon-separated, decimal comma,
  `dd/mm/yyyy`; columns `Tipo Titulo;Data Vencimento;Data Base;Taxa Compra
  Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha`).
  It holds the whole history in one file, newest first, and is updated
  each business day with the previous day. It is large, so it is
  downloaded in the background like the other market data, never inside a
  request, and refreshed once a day.
- Pure calculations in `core/`, no I/O there (the architecture test
  enforces the layers). Decimal money, as everywhere else.
- A new Alembic migration for the new tables.
- The CDB/LCI/LCA code keeps working unchanged.

## Approaches

1. **Reuse the CDB formula** with a new product type (Selic ≈ CDI,
   IPCA+ on the curve). Least work, but the value is the curve, not the
   market: it hides the losses and gains a title has when rates move, and
   ignores custody. Rejected: it gives the wrong number, which is the
   problem being fixed.
2. **Titles as tickers in Operações**, valued by the Tesouro price like a
   stock. Reuses average cost and the positions code, but the tax rules
   are the opposite of stocks (regressive income tax per purchase,
   withheld at source, not 15% on monthly gains), and the DARF page would
   need to skip them. Rejected.
3. **A Tesouro investment next to the CDB, valued by the Tesouro's daily
   price** (picked). One record per purchase, like a CDB; its own pure
   module for value and taxes; prices stored as one more market data
   series. Matches how the Tesouro itself tracks purchases and taxes.

## Left to the builder

- Storage: separate tables (`treasury`, its redemptions, and the daily
  prices keyed by title and date) vs. widening `fixed_income`. Separate is
  the expected choice, since the fields differ (quantity, unit price,
  title).
- How the coupon per unit is computed: the Prefixado com Juros Semestrais
  pays 10% a year on R$ 1,000 (two payments of (1.10^0.5 − 1) × 1000); the
  IPCA+ com Juros Semestrais pays 6% a year on the VNA, which can be built
  from the IPCA series the app already has. Payment dates per the
  Tesouro's rules.
- How custody is modeled: as a cost accrued daily and deducted from the
  net value and from the income tax base, charged in January and July and
  on redemption. Whatever is chosen is documented in the calculation
  rules.
- The title list in the form: titles present in the newest day of the
  file, plus older ones for back-dated purchases.
- IRPF codes: follow what the declaration already does for the CDB
  (Bens e Direitos group 04, income taxed at source).
