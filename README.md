# InvestTrack

[![CI](https://github.com/samuel-mendes-monteiro/InvestTrack/actions/workflows/ci.yml/badge.svg)](https://github.com/samuel-mendes-monteiro/InvestTrack/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.14-blue)
![TypeScript](https://img.shields.io/badge/react-TypeScript-blue)
![Coverage](https://img.shields.io/badge/coverage-98%25-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Website](https://img.shields.io/badge/site-investtrack.online-0969da)](https://investtrack.online)

> A personal investment portfolio tracker for the Brazilian stock market (B3), with live quotes and exact average-cost and profit calculations.

### 🌐 Try it at [investtrack.online](https://investtrack.online)

Create an account, import your B3 statement and see your portfolio, also on your phone. It runs on free plans, so the first visit after a quiet while takes up to a minute to wake the server.

![Carteira: net worth, totals, cumulative return against CDI and Ibovespa, the allocation and the goal wallets](docs/images/portfolio.jpg)

## The problem

People who invest through more than one broker don't get a single view of their portfolio. Each broker's app shows its own account only. Spreadsheets take effort, break easily and rarely calculate the **average cost** and **returns** correctly.

## The solution

InvestTrack is a web app where each person, with their own account, records their buy and sell trades and gets back:

- your current position in each asset
- the average cost (*preço médio*), including fees, adjusted automatically for stock splits, reverse splits and bonus shares
- realized and unrealized profit/loss, in R$ and in %
- dividends, JCP and FII distributions, **computed automatically** from what B3 publishes and what you owned on each record date, including income still to be paid
- how your portfolio is split across assets
- fixed income (CDB, LCI, LCA) at % of CDI, pre-fixed or IPCA+, valued daily with IOF and regressive income tax, with partial redemptions
- **Tesouro Direto** (Selic, Prefixado, IPCA+, Renda+, Educa+) at the Tesouro's own daily buy-back price, with B3's custody, IOF, income tax, sales and semiannual coupons; bought or sold by units or by the total in reais, at the day's price (adjustable to the broker's statement), with the titles on sale on the chosen day and each one's minimum
- a **Tesouro page** with the price history of each title held, its change over a day, 30 days and 12 months, and the semiannual interest received with its tax
- trades imported from **B3's trade statement** (Excel), with a preview and without duplicates
- your **time-weighted return** since the first trade or over the last 7 days, month, 6 months or year, compared with the CDI and the Ibovespa, split into what came from **prices** and what came from **income**, with a switch to leave income out
- your **net worth over time** and the **gain** in each period: how much it grew beyond the money you put in, fees included
- the **monthly income tax** on swing-trade sales of stocks, ETFs, BDRs and FIIs: the R$ 20,000 stock exemption, loss offsetting, the DARF (code 6015) with its due date, and the detail behind each month
- the **annual income tax declaration** (IRPF): Bens e Direitos, exempt and exclusively taxed income and Renda Variável, laid out the way the Receita's program asks for them, with a copy button on every value and the CNPJ of each asset and paying source
- one **Nova operação** dialog for everything: a trade, a fixed income investment or its redemption, a Tesouro purchase or sale
- a price suggested as you type a trade: the current quote for today, or B3's official close for an earlier day
- **goal wallets** (*carteiras por objetivo*): separate trades, fixed income and income by goal (retirement, a trip), each with an optional target amount and month and its progress

![Rentabilidade: cumulative return against CDI and Ibovespa, split into prices and income, with the income switch](docs/images/performance.jpg)

A new account is greeted with the ways to start (importing the statement, with a [step-by-step guide](web/src/help/ImportGuidePage.tsx), a first buy, or fixed income), and the profile page changes the password, downloads everything the account entered (JSON) or deletes the account with all of its data. Visitors see a product page before the login.

Quotes from B3 are fetched automatically from [brapi.dev](https://brapi.dev), and income events from B3's own website. Invalid operations, such as selling more shares than you own on that date, are refused with a clear message:

![Selling more than owned is refused, and the message says which wallet holds the shares](docs/images/validation.jpg)

## Core design principle

**The trade history is the single source of truth.**

Positions (quantity, average cost) are **never stored** in the database. They are always **recalculated** from the list of trades. Editing or deleting an old trade therefore updates everything automatically, and the data can never become inconsistent.

## Architecture

```mermaid
flowchart LR
    UI["<b>Frontend</b><br/>React + TypeScript"] -- "HTTP / JSON" --> API["<b>API</b><br/>FastAPI"]
    API -. "OpenAPI schema" .-> UI
    API --> Core["<b>Calculation core</b><br/>pure Python, no I/O"]
    API --> Repo["<b>Repository</b><br/>SQLAlchemy"]
    Repo --> DB[("SQLite / PostgreSQL")]
    API --> Prices["<b>Price cache</b><br/>15 min, fallback"]
    Prices -- "HTTPS + token" --> Brapi["brapi.dev"]
    Prices --> DB
    API --> Events["<b>Corporate events</b><br/>daily sync, kept forever"]
    Events -- "HTTPS" --> B3["B3 website"]
    Events --> DB
    API --> Market["<b>Market history</b><br/>background download"]
    Market -- "COTAHIST files" --> B3
    Market -- "SGS API" --> BCB["Central Bank (CDI, IPCA)"]
    Market -- "daily CSV" --> TT["Tesouro Transparente"]
    Market --> DB
```

The backend is split into layers, and imports only point downwards: `core` uses nothing else from the project, `sources` turn outside data into `core`'s types, `storage` uses both, and `api` uses everything. The calculation rules therefore run, and are tested, without a database or a network. [`tests/test_architecture.py`](tests/test_architecture.py) fails on an import in the wrong direction.

| Layer | Module | Responsibility |
|---|---|---|
| **api** | [`api/app.py`](investtrack/api/app.py) | Builds the app: data sources on `app.state`, routers under `/api`, the built web app on every other path |
| | [`api/routes/`](investtrack/api/routes) | One router per resource (`auth`, `operations`, `income`, `portfolio`, `fixed_income`, `treasury`, `imports`, `performance`, `tax`, `declaration`, `wallets`). Thin: JSON in, repository call, errors to status codes |
| | [`api/deps.py`](investtrack/api/deps.py) | Dependencies: database session, logged-in user from the session cookie, the `?wallet=` checked against the user, data sources, uploaded file |
| | [`api/errors.py`](investtrack/api/errors.py) | Domain errors as HTTP errors with stable codes and their extra fields |
| | [`api/schemas.py`](investtrack/api/schemas.py) | Request and response models (Pydantic); money as strings |
| | [`api/views.py`](investtrack/api/views.py) | Domain objects into responses, and the reads several routes share |
| | [`api/openapi.py`](investtrack/api/openapi.py) | Exports the API's OpenAPI schema, which the frontend's types are generated from |
| | [`api/web.py`](investtrack/api/web.py), [`emails.py`](investtrack/api/emails.py) | Serves the built web app with the SPA fallback; the emails' text |
| **core** | [`core/portfolio.py`](investtrack/core/portfolio.py) | Average cost, realized and unrealized profit, stock events. Pure functions: no database, no HTTP |
| | [`core/income.py`](investtrack/core/income.py) | Income (dividends, JCP, FII distributions): computed from events and trades, monthly totals |
| | [`core/performance.py`](investtrack/core/performance.py) | Time-weighted return and benchmarks (CDI, Ibovespa) |
| | [`core/fixed_income.py`](investtrack/core/fixed_income.py) | CDB, LCI and LCA: value from the CDI, a fixed rate or IPCA+, IOF and income tax |
| | [`core/treasury.py`](investtrack/core/treasury.py) | Tesouro Direto: value from the daily buy-back price, custody, IOF, income tax, sales and coupons |
| | [`core/statement_import.py`](investtrack/core/statement_import.py) | Decides which statement rows are new, already registered, in conflict or invalid |
| | [`core/tax.py`](investtrack/core/tax.py), [`calendar.py`](investtrack/core/calendar.py) | Monthly income tax on swing-trade sales, and the DARF's due date |
| | [`core/irpf.py`](investtrack/core/irpf.py), [`cnpj.py`](investtrack/core/cnpj.py) | The annual declaration's lines, and CNPJ validation (alphanumeric included) |
| | [`core/buckets.py`](investtrack/core/buckets.py), [`goals.py`](investtrack/core/goals.py) | Stock events shared out across wallets, and a goal's progress |
| **sources** | [`sources/b3.py`](investtrack/sources/b3.py) | The only module that knows B3's corporate events and issuers' URLs and JSON format |
| | [`sources/b3_statement.py`](investtrack/sources/b3_statement.py) | Reads B3's trade statement (Excel); the only module that knows its format |
| | [`sources/brapi.py`](investtrack/sources/brapi.py) | The only module that knows brapi's URL and JSON format |
| | [`sources/history.py`](investtrack/sources/history.py) | Clients and parsers for COTAHIST files, the Ibovespa table and the CDI and IPCA series |
| | [`sources/tesouro.py`](investtrack/sources/tesouro.py) | The only module that knows Tesouro Transparente's price file (URL and CSV format) |
| | [`sources/email.py`](investtrack/sources/email.py) | Sends the password reset email (Resend), or logs the link when no key is set |
| **storage** | [`storage/models.py`](investtrack/storage/models.py), [`db.py`](investtrack/storage/db.py) | Tables (SQLAlchemy), exact decimals on SQLite and PostgreSQL, engine and migrations on startup |
| | [`storage/repository.py`](investtrack/storage/repository.py) | Saves and reads each user's data; validates every change through the calculation core |
| | [`storage/events.py`](investtrack/storage/events.py) | Stores B3 events (income, splits, bonus shares), synced once a day, with fallback to what is stored |
| | [`storage/market_data.py`](investtrack/storage/market_data.py) | Stores daily prices, Ibovespa, CDI, IPCA and the Tesouro's prices; downloads only what is missing, in the background |
| | [`storage/prices.py`](investtrack/storage/prices.py) | Quote cache with fallback to the last known price |
| | [`storage/wallets.py`](investtrack/storage/wallets.py) | Creates, renames and deletes goal wallets |
| | [`storage/issuers.py`](investtrack/storage/issuers.py) | Issuers' CNPJs from B3, asked once a day at most per ticker |
| | [`storage/migrations/`](investtrack/storage/migrations) | Alembic migrations, applied automatically when the API starts |
| | [`storage/auth.py`](investtrack/storage/auth.py) | Accounts, Argon2id password hashes, session and reset tokens, the login limit |
| | [`storage/demo.py`](investtrack/storage/demo.py) | Seeds a demo account with sample data (`python -m investtrack.storage.demo`) |
| **web** | [`web/src/api/`](web/src/api) | Typed API client: session, error codes translated into Portuguese, one hook per endpoint |
| | [`web/src/shell/`](web/src/shell) | The logged-in frame: sidebar with the wallet picker, page header, the list of pages |
| | [`web/src/format.ts`](web/src/format.ts) | Brazilian formatting of the API's decimal strings, exact (BigInt), never through a float |
| | [`web/src/styles/`](web/src/styles) | Design tokens (`tokens.css`) and one stylesheet per area |
| | [`web/src/`](web/src) | One folder per screen: `portfolio` (Carteira), `networth` (Patrimônio), `performance` (Rentabilidade), `income` (Proventos), `operations`, `tax` (Imposto and the annual declaration), `wallets`, `fixed-income`, `treasury` (Tesouro), `profile`, `auth`, `landing`, `legal`, `help` |

### Repository layout

```
investtrack/            Python backend (one package, four layers)
  core/                 pure calculations: positions, income, TWR, fixed income, Tesouro, tax, IRPF
  sources/              clients and parsers for B3, brapi, the Central Bank, Tesouro Transparente, Resend
  storage/              SQLAlchemy models, repository, caches, accounts, Alembic migrations
  api/                  FastAPI app, routes, schemas, dependencies, OpenAPI export
tests/                  pytest suite (one file per module, plus API and architecture tests)
web/                    React + TypeScript frontend (Vite), one folder per screen
deploy/                 the container's entrypoint
docs/                   architecture PDF, calculation rules, decisions, API, screenshots
  superpowers/          design specs, implementation plans and manual test scripts per feature
Dockerfile, render.yaml how the single image is built and deployed
```

## Documentation

| Document | What's in it |
|---|---|
| [**Architecture (PDF)**](docs/architecture.pdf) | The maintainer's guide: layers, request flow, data model, frontend, deploy, and how to add a feature |
| [Calculation rules](docs/calculation-rules.md) | Average cost, stock events, income, fixed income, Tesouro Direto, B3 import, goal wallets, monthly tax, IRPF, TWR, net worth |
| [Technical decisions](docs/technical-decisions.md) | Why the code is the way it is: money without floats, data sources, sessions, storage, deploy |
| [HTTP API](docs/api.md) | Every route under `/api` (also live at `/api/docs`) |
| [Feature specs and plans](docs/superpowers) | The design and plan written before each recent feature |

## Testing

```bash
pytest --cov
```

816 tests, 98% coverage. Tests never touch the internet: the HTTP session, the quote source and even the clock are replaced by fakes, so they are fast, deterministic and don't spend the API quota. They run on an in-memory SQLite database, and on PostgreSQL when `TEST_DATABASE_URL` is set.

```bash
cd web && npm test
```

211 frontend tests ([Vitest](https://vitest.dev) and Testing Library) drive the screens like a user (typing, clicking, uploading a statement) against a fake API, and check what is shown and what is sent.

Every push runs, with [GitHub Actions](.github/workflows/ci.yml), the linter, the formatter check and the tests on Python 3.12 and 3.14, the tests again on PostgreSQL, the frontend's linter, type check, tests and build, and builds the Docker image.

The calculation tests include the worked example used to design the rules:

| Trade | Quantity | Average cost | Realized profit |
|---|---|---|---|
| Buy 100 PETR4 at R$ 30 | 100 | R$ 30.00 | R$ 0 |
| Buy 100 PETR4 at R$ 40 | 200 | R$ 35.00 | R$ 0 |
| Sell 50 PETR4 at R$ 50 | 150 | R$ 35.00 (unchanged) | R$ 750 |
| Quote at R$ 38 | 150 | R$ 35.00 | Unrealized: R$ 450 (+8.57%) |

## Getting started

Requires Python 3.12+ and Node.js 20.19+ or 22.12+ (what Vite 8 needs).

```bash
git clone https://github.com/samuel-mendes-monteiro/InvestTrack.git
cd InvestTrack
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cd web && npm ci && cd ..
```

Tests use an in-memory SQLite database. To run them on PostgreSQL too, as CI does, point `TEST_DATABASE_URL` at an empty database (every table in it is dropped):

```bash
TEST_DATABASE_URL=postgresql://user:pass@localhost/investtrack_test pytest
```

Quotes come from brapi.dev. Copy the example settings and add your free brapi token (without a token, only PETR4, VALE3, MGLU3 and ITUB4 work):

```bash
cp .env.example .env
```

Optionally, create a database with a demo account, sample trades, income, fixed income and Tesouro titles (it prints the email and password to log in with):

```bash
python -m investtrack.storage.demo
```

Or create your own account on the login screen. Migrations run when the API starts; to create a new one after changing the models, use `alembic revision --autogenerate -m "..."`.

Start the API (`API_DOCS=1` turns on the interactive docs at http://localhost:8000/api/docs; they are off in production):

```bash
API_DOCS=1 uvicorn investtrack.api:app --reload
```

In another terminal, start the web interface (http://localhost:5173):

```bash
cd web
npm run dev
```

After changing the API's routes or schemas, regenerate the frontend's types (and fix whatever no longer type-checks):

```bash
cd web
npm run gen:api
```

The API reference is in [docs/api.md](docs/api.md), and live at http://localhost:8000/api/docs.

### Running it like production

The image serves the API and the web app together on port 8000:

```bash
docker build -t investtrack .
docker run -p 8000:8000 -v investtrack-data:/data --env-file .env investtrack
```

### Deploying for free: Render + Neon

This is how [investtrack.online](https://investtrack.online) runs. [Render](https://render.com)'s free plan runs the Docker image but has no disk, so the database is PostgreSQL on [Neon](https://neon.tech)'s free plan. [`render.yaml`](render.yaml) has the settings.

1. On Neon, create a project in **AWS US East 1 (N. Virginia)** and copy its connection string.
2. On Render, **New → Blueprint**, pick this repository, and fill in `DATABASE_URL` (the Neon string) and `BRAPI_TOKEN`.
3. Every push to `main` deploys again. Migrations run when the app starts.
4. For your own domain: on Render, **Settings → Custom Domains**, then at the domain's DNS an `A` record for `@` pointing to `216.24.57.1` and a `CNAME` for `www` pointing to the service's `onrender.com` address. Render issues the HTTPS certificate and redirects `www` to the bare domain.

The service's `onrender.com` address gets a random suffix and keeps it: renaming the service doesn't change it. The free service sleeps after 15 minutes without visits, and the next visit takes about a minute to wake it. A year of B3 history takes about 35 MB of the database.


## Configuration

| Variable | Default | Description |
|---|---|---|
| `BRAPI_TOKEN` | *(empty)* | brapi.dev token |
| `PRICE_CACHE_MINUTES` | `15` | How long a quote is reused |
| `DATABASE_URL` | `sqlite:///investtrack.db` | SQLite or PostgreSQL (`postgres://` and `postgresql://` URLs use psycopg 3) |
| `PORT` | `8000` | Port the Docker image listens on (Render sets it) |
| `API_URL` | `http://localhost:8000` | Where the frontend's dev server forwards `/api` (read by `npm run dev`) |
| `WEB_DIST` | *(empty)* | The built web app (`web/dist`) for the API to serve; set in the Docker image |
| `PUBLIC_URL` | `http://localhost:5173` | Where the site lives, for the links in emails (never read from the request) |
| `RESEND_API_KEY` | *(empty)* | [Resend](https://resend.com) key for password reset emails; without it the link is only logged |
| `MAIL_FROM` | `InvestTrack <nao-responda@investtrack.online>` | Sender, on a domain verified at Resend |

## Roadmap

- [x] Calculation core with tests
- [x] Database (SQLAlchemy)
- [x] REST API (FastAPI)
- [x] Live quotes (brapi) with caching
- [x] Streamlit UI (replaced by React in v1.0)
- [x] CI with GitHub Actions
- [x] **v0.2:** dividends, JCP and REIT (FII) income
- [x] Stock splits, reverse splits and bonus shares
- [x] Attributed cost of bonus shares (*custo atribuído*)
- [x] **v0.3:** historical performance with time-weighted return (TWR), compared with CDI and Ibovespa
- [x] **v0.4:** fixed income (CDB, LCI, LCA)
- [x] **v0.5:** login and multiple users
- [x] **v0.6:** import B3 trade statements
- [x] **v0.7:** partial redemptions and IPCA+ fixed income, editing operations, login rate limiting
- [x] **v1.0:** React + TypeScript frontend, typed from the API's OpenAPI schema
- [x] **v1.0:** one Docker image with the API and the web app, session in an HttpOnly cookie
- [x] **v1.1:** live at [investtrack.online](https://investtrack.online), free on Render with PostgreSQL on Neon; backend split into layers
- [x] **v1.1:** redesigned screens, Patrimônio page with the gain net of deposits, return split into prices and income, product page, onboarding and import guide, price suggestions, profile with password change and account deletion, editable fixed income
- [x] Password reset by email
- [x] Monthly income tax with the DARF (swing trade)
- [x] Annual income tax declaration (IRPF)
- [x] Goal wallets (*carteiras por objetivo*) with progress towards each goal
- [x] Redesigned web app: monochrome theme, sidebar with the wallet picker, new landing and Proventos pages
- [x] Tesouro Direto, valued at the Tesouro's daily prices, with its own page, coupons, sales and purchase by total
- [ ] Pro plan (R$ 99/year): income tax, the annual declaration, unlimited goal wallets and PDF reports

## License

[MIT](LICENSE)
