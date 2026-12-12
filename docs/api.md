# HTTP API

The interactive reference (Swagger) runs at `/api/docs` on any instance, e.g. http://localhost:8000/api/docs. The contract the frontend is typed from is [`web/openapi.json`](../web/openapi.json).

Every route is under `/api`. All except `/api/health`, `/api/auth/register` and `/api/auth/login` need the session cookie that `/api/auth/login` sets (with curl: `-c cookies.txt` on the login, `-b cookies.txt` afterwards).

The pages' routes (`GET /portfolio`, `/performance`, `/income`, `/income/monthly`, `/operations`, `/stock-events`, `/fixed-income` and `/treasury`) take an optional `?wallet=` id: only that wallet; absent, everything. The B3 import and its preview take the same parameter as where the trades go (absent: Geral), and `POST /operations`, `/fixed-income` and `/income` a `wallet_id` in the body (null: Geral). Tax routes ignore wallets.

| Method | Route | Description |
|---|---|---|
| `POST` | `/auth/register` | Create an account (409 if the email is taken) |
| `POST` | `/auth/login` | Start a session, valid for 30 days, in an HttpOnly cookie (429 after too many failures) |
| `POST` | `/auth/logout` | End the session |
| `GET` | `/auth/me` | The logged-in user, and since when the account exists |
| `POST` | `/auth/password` | Change the password (403 if the current one is wrong); ends every other session |
| `POST` | `/auth/delete-account` | Delete the account and all of its data, after the password |
| `GET` | `/auth/export` | Everything the account entered, as a JSON file |
| `POST` | `/auth/password-reset` | Email a link to set a new password (always 204, so it doesn't reveal which emails have accounts; 429 after too many) |
| `POST` | `/auth/password-reset/confirm` | Set the new password from the link; ends every session |
| `POST` | `/operations` | Record a buy or sell (422 if selling more than owned) |
| `GET` | `/operations` | List operations, optionally filtered by `?ticker=` |
| `PUT` | `/operations/{id}` | Edit an operation, e.g. to add the fees of an imported trade (409 if a sale or an income would be left without shares) |
| `DELETE` | `/operations/{id}` | Delete an operation (409 if a later sale or an income depends on it) |
| `POST` | `/operations/move` | Move operations to a wallet or to Geral (`wallet_id` null), all or none (422 if a bucket would sell more than it holds) |
| `GET` | `/income` | Computed and manual income, including pending; filter by `?ticker=` and `?year=` |
| `GET` | `/income/monthly` | Net income received per month and type, optionally for one `?year=` |
| `POST` | `/income` | Record income manually (422 if the ticker wasn't bought by then) |
| `DELETE` | `/income/{id}` | Delete a manual income |
| `PUT` | `/income/{id}/wallet` | Move a manual income to a wallet or to Geral (422 if that bucket had not bought the ticker by then) |
| `GET` | `/stock-events` | Splits, reverse splits and bonus shares that changed one of your positions |
| `PUT` | `/stock-events/{ticker}/{date}/unit-cost` | Attributed cost of a bonus event (404 if there is no bonus on that date) |
| `DELETE` | `/stock-events/{ticker}/{date}/unit-cost` | Back to zero cost |
| `GET` | `/portfolio` | Positions, live prices, income received and portfolio totals (`syncing` while fixed income is being valued) |
| `GET` | `/prices/{ticker}` | Price for a new trade: the current quote, or B3's close for an earlier `?date=` (404 if unknown) |
| `POST` | `/fixed-income` | Register a CDB, LCI or LCA: % of CDI, pre-fixed or IPCA+ |
| `GET` | `/fixed-income` | Each investment with gross value, IOF, income tax and net value |
| `PUT` | `/fixed-income/{id}` | Edit an investment (422 if a withdrawal no longer fits) |
| `PUT` | `/fixed-income/{id}/redemption` | Early redemption on a date (`null` undoes it) |
| `POST` | `/fixed-income/{id}/partial-redemptions` | Withdraw part of an investment (422 if not less than its value that day) |
| `DELETE` | `/fixed-income/{id}/partial-redemptions/{rid}` | Undo a partial redemption |
| `DELETE` | `/fixed-income/{id}` | Delete an investment |
| `PUT` | `/fixed-income/{id}/wallet` | Move an investment to a wallet or to Geral |
| `PUT` | `/fixed-income/{id}/cnpj` | The issuing bank's CNPJ, for the annual declaration |
| `GET` | `/treasury/titles?day=` | Tesouro titles on sale that day, with price and rate (starts the price download the first time) |
| `GET` | `/treasury/history?kind=&maturity=&since=` | One title's buy-back price since a day, and its change in a day, 30 days and 12 months |
| `POST` | `/treasury` | Register a Tesouro Direto purchase: title (kind and maturity), date, units, price paid |
| `GET` | `/treasury` | Each purchase at the last buy-back price, with custody, IOF, income tax, sales and coupons |
| `PUT` | `/treasury/{id}` | Edit a purchase (422 if a sale no longer fits) |
| `POST` | `/treasury/{id}/sales` | Sell units back (422 `SALE_TOO_LARGE` if more than held that day) |
| `DELETE` | `/treasury/{id}/sales/{sid}` | Undo a sale |
| `DELETE` | `/treasury/{id}` | Delete a purchase |
| `PUT` | `/treasury/{id}/wallet` | Move a purchase to a wallet or to Geral |
| `PUT` | `/treasury/{id}/cnpj` | The broker's CNPJ, for the annual declaration |
| `GET` | `/wallets` | The goal wallets with each goal's progress; `?progress=false` skips the valuation and returns only names and goals |
| `POST` | `/wallets` | Create a wallet, with an optional goal (amount and month); 409 if the name is taken, "Geral" included |
| `PUT` | `/wallets/{id}` | Rename a wallet or change its goal |
| `DELETE` | `/wallets/{id}` | Delete a wallet; everything in it moves to Geral |
| `POST` | `/imports/b3/preview` | What importing a B3 trade statement (raw `.xlsx` body) would add; saves nothing |
| `POST` | `/imports/b3` | Import the statement's new trades in one transaction |
| `GET` | `/performance` | Daily TWR (with and without income), CDI, Ibovespa, net worth and money put in, for `?period=7D`, `1M`, `6M`, `1Y` or `ALL` (downloads missing history in the background) |
| `GET` | `/tax/settings`, `PUT` | Where the tax starts: first month and losses carried in |
| `PUT` | `/tax/classes/{ticker}` | Correct how a ticker is taxed |
| `GET` | `/tax/{year}` | Each month of the year: result, tax, DARF and due date |
| `GET` | `/tax/{year}/{month}` | The sales and calculation behind one month |
| `PUT` | `/tax/darf/{year}/{month}` | Mark a month's DARF as paid (`DELETE` unmarks it) |
| `GET` | `/tax/{year}/declaration` | The annual declaration's sheets for a year |
| `PUT` | `/tax/cnpj/{ticker}` | The user's CNPJ for a ticker (`DELETE` goes back to B3's) |
| `GET` | `/health` | Health check |
