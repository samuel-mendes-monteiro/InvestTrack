# Calculation rules

How InvestTrack computes positions, income, fixed income, tax and returns. The code lives in [`investtrack/core/`](../investtrack/core); every rule here has tests in [`tests/`](../tests).

**Buy:** the average cost is recalculated, and fees are added to the cost.

```
new_avg = (current_qty × current_avg + bought_qty × price + fees) / (current_qty + bought_qty)
```

**Sell:** the average cost **does not change**. The difference becomes realized profit (or loss).

```
realized_profit += sold_qty × (sell_price − avg) − fees
```

Trades are processed **in date order** (not in the order they were entered), and a sale can never leave a negative quantity. Selling a whole position resets the average cost, so a later purchase starts fresh.

**Splits, reverse splits and bonus shares** (*desdobramentos*, *grupamentos*, *bonificações*) are applied at the end of their record date, after that day's trades:

```
new_qty = floor(qty × multiplier)        e.g. 1:2 split → × 2, 10:1 reverse split → × 0.1
new_avg = total_cost / (qty × multiplier)
```

- Splits and reverse splits **don't change the total cost**: 100 shares at R$ 30 become 200 at R$ 15.
- Fractions are dropped, because B3 sells them in an auction and pays the holder in cash. Their share of the cost leaves with them, so the average price is the same as without rounding. The auction cash is not tracked.
- Bonus shares enter with the **cost attributed by the company** (*custo atribuído*), which raises the total cost. B3 doesn't publish this value in its data (it is only in each company's notice to shareholders), so it is typed once per bonus event; until then the new shares count at zero cost and the UI warns about it.

**Income (*proventos*)** is computed, never typed, just like positions:

```
gross = shares held at the end of the record date (data com) × value per share
net   = gross − tax withheld   (15% on JCP; dividends and FII distributions: none)
```

- Owning the shares at the **end of the record date** gives the right, even if they are sold before the payment. A purchase on the record date itself counts.
- Income **does not change the average cost**, following Brazilian tax rules. It is tracked as a separate result.
- Announced income with a future payment date is shown as **pending** and not counted as received yet.
- Since it is recalculated from the trades, fixing an old trade fixes the income too.
- For what B3 doesn't publish (BDRs, income older than the history B3 shows), income can be entered manually, as the total shown in the broker statement.

**Fixed income** has no market price: its value comes from a formula, using the CDI already downloaded for the benchmarks and the IPCA from the Central Bank (SGS series 433).

```
% of CDI:   value = amount × Π (1 + CDI_day × percentage)      (each business day)
pre-fixed:  value = amount × (1 + annual_rate) ^ (business_days / 252)
IPCA+:      value = pre-fixed value × IPCA accumulated since the start
```

- Business days come from the CDI series itself: the Central Bank publishes a rate only on business days, so it doubles as the official calendar.
- If redeemed today, a CDB pays IOF on the gain within 30 days (96% on day 1 down to 0% on day 30) and income tax on the rest of the gain: 22.5% up to 180 days, 20% up to 360, 17.5% up to 720 and 15% after that. LCI and LCA are tax exempt.
- Applying is an inflow and redeeming an outflow, so fixed income joins the portfolio's value and its TWR. An LCI at 100% of the CDI earns exactly the CDI.
- For IPCA+, each month's IPCA is spread over its calendar days. A month's IPCA only comes out around the 10th of the next one; until then the last published month is repeated and the value is flagged as an estimate. (Banks and the Tesouro use an anniversary date and business days; over whole months the result is the same.)
- An investment applied after the last business day with a published CDI (today, or on a weekend) is worth exactly what was applied: no day has passed to earn anything or to owe tax.
- Investments can be edited after the fact; their redemption and partial redemptions stay, and an edit they would no longer fit (a smaller amount than what was withdrawn, say) is refused.
- **Partial redemptions** keep the rest running. Since the value grows in proportion to the money invested, withdrawing R from a value V leaves (1 − R/V) of everything, principal included. Each withdrawal pays tax on its own share of the gain, at the rate for the days since the start. A withdrawal must be smaller than the value on that day (taking everything is the full redemption) and on a business day with a known value.

**Tesouro Direto** has a market price: the Tesouro buys every title back each business day at a price it publishes (*PU de venda*), and that price moves with interest rates. The prices come from Tesouro Transparente's open file (one CSV with every title since 2002, downloaded in the background once a day, and only for accounts that hold Tesouro).

```
value = units held × last published buy-back price
```

- **Buying**: only a title on sale on the purchase day (it has a buy price in the file), at that day's buy price unless the user adjusts it to the broker's statement. The units are in hundredths; typing a total in reais buys the whole hundredths it pays for, rounded down. The Tesouro's minimum is R$ 30 and 0,01 title, so for a title worth over R$ 3,000 (the Selic) the hundredth is the real minimum.
- Each purchase is valued on its own, with its own date, so each has its own income tax bracket. A day without a price (weekend, holiday, today before the file is updated) uses the last one; a purchase made after the last published day is worth what was paid.
- **Custody**: B3 charges 0.20% a year on the value, accrued each calendar day. Tesouro Selic is exempt on the first R$ 10,000 the investor holds in Tesouro Selic: only the share above it pays, the same share for every Selic purchase. B3 collects it in January and July; the app tracks no cash, so the custody accrued since the purchase is deducted from the net value and, as the Tesouro does, from the gain before income tax.
- IOF and income tax on the gain as for a CDB (above).
- **Sales** are by units, at the price the Tesouro paid. Each unit carries the same custody, so a sale takes the custody of the units it sells. Selling more units than are held that day is refused.
- **Coupons** (titles *com Juros Semestrais*), for the units held the day before: Prefixado, 10% a year on R$ 1,000, i.e. 1000 × (1.10^0.5 − 1) per unit on 1 January and 1 July; IPCA+, 6% a year on the VNA, i.e. VNA × (1.06^0.5 − 1) on the 15th of the maturity's month and of the month six months off it. The VNA is R$ 1,000 on 15/07/2000 grown by each month's IPCA, which counts from the 15th of the next month; a month not published yet repeats the last one, and the coupon is an estimate. Income tax is withheld on the whole coupon at the rate for the days since the purchase. (The Tesouro deducts from the first coupon the interest already accrued when the title was bought; the app doesn't, so that coupon's tax is a little higher here.)
- At **maturity** a title still held is paid at its last price on or before the maturity date (the file stops a few days before it). For titles with coupons that price already includes the last coupon, so it is not counted again. From the day after the maturity nothing is held: the title leaves the portfolio, the Selic custody exemption and the next years' Bens e Direitos. The Tesouro Prefixado shows its value at maturity: R$ 1,000 per unit.
- In the return, buying is money in and sales, coupons and the maturity are money out, like fixed income.
- In the **annual declaration**, Tesouro is in Bens e Direitos group 04, code 02, at its **cost** (units held × price paid), as the Receita asks for titles; the gains of sales, coupons and maturities, net of custody and taxes, go to the exclusively taxed line of financial investments, by broker (the broker's CNPJ is typed in the report). IGP-M+ titles are not supported: no longer sold, and their coupons need the IGP-M. Educa+ and Renda+ are named by the year their monthly payments start (the file's maturity is the last payment, 4 and 19 years later); those monthly payments are not counted yet, so a title already paying them (Educa+ 2026 since January 2026) shows a value and a return below the real ones, with a warning.

**Importing B3's trade statement** (Área do Investidor → Extratos → Negociação, in Excel) shows a preview first. Each row is:

- **new**, to be added;
- **already registered**: operations with the same date, type, ticker and price, imported before or typed by hand, in any wallet, add up to the row's quantity (fees don't count: the statement has none). What a row matches is used up, so two identical trades on the same day are two trades, and overlapping statements import each trade once;
- **rejected**, if that ticker's trades would sell more than owned: its new rows stay out, since half a history gives an average price that matches nothing;
- **conflict** (`CONFLICT`), when only part of the row's quantity is already registered (60 of a statement's 100 shares, say, typed into a wallet): it is never imported, and the preview lists it to be fixed by hand. Because matching is by sum, 100 shares split by hand as 60 + 40 between two wallets are already registered;
- **skipped**, for options, forward and futures markets.

The new trades go to the selected wallet (or Geral).

Fractional-lot tickers become the regular ones (`RECV3F` is `RECV3`). Imported trades have no fees, because the statement doesn't have them.

**Goal wallets.** Every operation, fixed income and manual income row lives in one bucket: a wallet, or Geral (no wallet). Geral has two roles: it is a bucket of its own, where whatever was entered without a wallet stays, and, when selected, it is the view of **everything**, every wallet included. A sale can't exceed what its own bucket holds: with 40 ITSA4 in Geral and 60 in a wallet, selling 100 from Geral is refused, and the message says where the other 60 are. Tax ignores wallets: it is due on the CPF's total.

Stock events are applied by B3 to the total, with floor rounding, and rounding each bucket separately would lose shares (15 and 7 shares after a 10% bonus give 16 + 7, but 22 give 24). So the buckets **share out the total's new quantity**: each gets the floor of its exact quantity, and the shares left over go one at a time to the largest fractional parts (ties: Geral first, then the oldest wallet). In the example, 16.5 → 16 and 7.7 → 8: the buckets always add up to the total. Computed income of a wallet uses that wallet's quantity on the record date. Deleting a wallet moves everything in it to Geral.

**Monthly income tax** (swing trade only; day trade is not supported) is recalculated from the trades on every request, never stored, following IN RFB 1.585/2015 and the Receita's *Perguntas e Respostas*:

- Two groups, each with its own accumulated loss: **Comum** (stocks, units, ETFs, BDRs) at 15% and **FII** at 20%. Fixed-income ETFs are left out: the fund pays their tax.
- Stock gains are exempt in a month whose stock sales total up to R$ 20,000; that month's stock losses still accumulate. Units don't count as stocks here.
- A month's result minus the accumulated loss is taxed when positive and becomes the new loss when negative. Losses never expire.
- The 0.005% withheld at source (IRRF) is estimated per day, since the statement doesn't carry it, and offsets the month's tax.
- A DARF under R$ 10 is not paid: it moves to the next month. The DARF (code 6015) is due on the last business day of the following month.
- Where to start is the user's: the first month the app calculates and the losses carried in from before it. A ticker taxed differently from its type (an ETF that is really fixed income) can be corrected per user. A DARF marked as paid keeps the amount paid, so a later edit shows "paid R$ X, recalculated R$ Y".

**Annual declaration (IRPF).** The same trades give the declaration's sheets for a year: Bens e Direitos (each asset held on 31/12 at its cost, with its *discriminação* written), Rendimentos Isentos, Tributação Exclusiva and Renda Variável (the monthly results above). Each asset's CNPJ comes from B3 when it has one; funds (FIIs, ETFs) have none there, so the user types it, and a correction is kept per user. The codes come from the IRPF 2026 program and the page asks to confirm them in the next one.

**Performance** is the time-weighted return (TWR), which measures how the assets did regardless of when money was put in or taken out:

```
daily_return = (value_at_close + income_paid + money_out) / (previous_value + money_in) − 1
TWR          = (1 + r₁) × (1 + r₂) × … − 1
```

- Buys are inflows and sells are outflows (fees included). Money put in works from the start of the day and money taken out until its end: a buy's first day counts from the trade price to the close, on top of what was already there, and a sale counts from the previous close to its price. Putting in ten times more money doesn't change the return, and a large buy into a small portfolio doesn't inflate it (R$ 1000 bought into R$ 10, closing 10% up, is +9.9%, not +1000%).
- Income counts as return, net of withheld tax.
- Shares are valued at the official close of each day. A day without trades in an asset uses its last close.
- The CDI is accumulated over the same days (each day's rate is earned overnight), and the Ibovespa from the close before the first trade.
- The same TWR is also computed **without income**. That is the part that came from prices (and fees); for a single purchase it equals the position's result. The screen shows both as two parts that add up to the total, `Cotação +7,07% · Proventos +2,01%`, and a switch moves the chart to the price-only line.
- A period (7D, 1M, 6M, 1A) is measured from the last close on or before its start: every series is rebased there, `(1 + R_end) / (1 + R_base) − 1`, which is exact for chained returns. 7 days are calendar days, so on a Friday it starts from the Friday before.

**Net worth and gain.** The net worth chart shows, at each close, the stocks at that close plus fixed income **net** of taxes (the same number as the Patrimônio card), and a last point for **now**, with live quotes, so a sale or redemption made today shows at once. Its headline is the gain, not the change:

```
money_in = buys (with fees) − sales (net of fees) + fixed income applied − redeemed
gain     = (net_worth_end − net_worth_start) − (money_in_end − money_in_start)
```

Over the whole history it starts from nothing, so the first purchase, fees included, counts as money put in: buying at R$ 1,966.00 plus R$ 7.90 of fees and being worth R$ 2,113.50 is a gain of R$ 139.60, the same as the position's result, not R$ 147.50. Income paid out leaves the portfolio as cash, so it is not part of this gain (it is part of the return above).
