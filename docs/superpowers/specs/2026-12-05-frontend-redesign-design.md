# Frontend redesign — design

Date: 2026-12-05 · Status: draft, awaiting approval

## Intent

The site looks amateur and "made by AI", and it should inspire trust: people
type their whole portfolio into it, and some will later pay for Pro. The
charts are the part the user likes most and must not change. What bothers
them is how the cards are arranged and the wallet selector in the top bar.

What makes it read as "AI-made" today: a navy background, a hero card with a
blue gradient and glow, every block in its own rounded, bordered box, a
pill-shaped active tab, and blue everywhere.

## Goals

- A calm, sober look that reads as a serious financial tool, on desktop and
  phone, in dark and light mode.
- A left sidebar for the logged-in app, with the wallet picker at its top, so
  you are "inside" a wallet.
- Fewer boxes: numbers grouped in bands separated by rules and whitespace.
- A rewritten landing page that sells what the app does today, including
  monthly tax/DARF, the annual IRPF report and goal wallets.
- Login, sign-up and password reset screens restyled to match.

## Non-goals

- Changing the charts: their shape, series colors, legends, period buttons
  and the "Incluir proventos" switch stay as they are (see Constraints).
- New features, API changes, or changing what any page computes.
- Pricing or a Pro section on the landing page (Pro doesn't exist yet).
- Changing routes/URLs.

## Anti-goals (a failure even if it works)

- Trading one generic look for another (gradients, glassmorphism, glowing
  accents, emoji, stock illustrations, the default shadcn look).
- The landing promising anything the app doesn't do today.
- Breaking accessibility that exists today (labels, aria, keyboard use of
  menus and dialogs, reduced motion).

## Decisions taken with the user

1. **Layout A — sidebar.** Desktop: a fixed left sidebar with the logo, the
   wallet picker, the six areas (Carteira, Patrimônio, Rentabilidade,
   Proventos, Imposto, Operações) and, at the bottom, the account (avatar +
   e-mail opening Perfil / Sair). The content area has a slim header with the
   page/wallet name on the left and "ocultar valores" + "Nova operação" on the
   right.
2. **Carteira page:** no hero card. "Patrimônio" is a big number with its
   detail line, then one row of figures (Investido, Resultado, Lucro
   realizado, Proventos) as plain label/value pairs, then the goal as a thin
   line (progress bar + "1% de R$ 1 mi · dez/2040" + Editar), then a rule,
   then the return chart and the distribution side by side. Same data and help
   texts as today.
3. **Style: monochrome.** Black/white/greys. Colour only for gain/loss green
   and red, and inside the charts. The primary button is solid (light on dark,
   dark on light); links and secondary actions are grey or underlined, not
   blue.
4. **Scope:** every logged-in page, the landing, login/sign-up and password
   reset, the legal and help pages, dialogs.
5. **Landing content is rewritten**, everything presented as free, no prices.
6. **Approach 1** (below).

## Approaches

1. **Rewrite the existing plain CSS (chosen).** New tokens, new shell, every
   area restyled reusing today's class names where they fit; `index.css`
   split into one file per area while at it. Components and tests mostly
   untouched. Picked because it delivers the full change without discarding
   working code.
2. **Tailwind + shadcn/ui.** Ready-made components, but every component's
   markup and many tests get rewritten, and it is the very look that reads as
   "AI-made". Rejected.
3. **Tokens + shell only.** Fast, but the boxed cards and spacing that feel
   amateur stay. Rejected.

## Constraints found in the code

- **The charts read `var(--accent)`** (Carteira line and area in
  `PerformanceChart`, `NetWorthChart`; dividends in `MonthlyChart`) and
  `--border`, `--muted`, `--surface`, `--text` for grid, axes and tooltip.
  Monochrome would turn the Carteira line white. So: add a `--chart-1` token
  that keeps today's blue (`#0969da` light / `#4493f8` dark) and point the
  three charts' `var(--accent)` at it. Grid/axis/tooltip tokens may shift to
  the new greys; that is the only visible chart change (mine to call: it keeps
  them legible on the new background). Distribution's hard-coded palette is
  untouched.
- The logo mark (`Icons.tsx`) fills with `var(--accent)`; it becomes
  monochrome (my call; trivial to revert).
- Layout today: top bar, which becomes a bottom tab bar at ≤ 900px. Pages use
  `.card`, `.card-head`, `.metric`, `.metric-hero`, `.metrics`,
  `.portfolio-top` and friends in a single 2,378-line `web/src/index.css`.
- Wallet picker today is a native `<select>` with a "Gerenciar carteiras…"
  option (`wallets/WalletSelect.tsx`, tested in `WalletSelect.test.tsx`).

## Design

### Tokens (`web/src/styles/tokens.css`)

Dark: `--bg #000`, `--surface #0a0a0a`, `--raised #111` (hover / selected nav),
`--border #222`, `--text #ededed`, `--muted #8f8f8f`, `--primary #ededed`
(button bg) with `--on-primary #000`, `--positive #3fb950`, `--negative
#f85149`, `--chart-1 #4493f8`.
Light: `--bg #fff`, `--surface #fafafa`, `--raised #f0f0f0`, `--border #e8e8e8`,
`--text #111`, `--muted #6f6f6f`, `--primary #111`, `--on-primary #fff`,
`--positive #1a7f37`, `--negative #cf222e`, `--chart-1 #0969da`.
Keep `--accent` as an alias of `--primary` only if something still needs it;
otherwise remove it. Focus ring: 2px `--text` outline with offset (visible in
both modes). Radius: 6px controls, 8px panels, no pill shapes except the
avatar. No gradients, no glow; shadow only on floating things (menus,
dialogs).

Exact values are the builder's to tune against contrast (body text and
muted text ≥ 4.5:1 on `--bg`).

### Type

Inter, self-hosted via `@fontsource-variable/inter` (one small dependency, no
request to Google). `font-variant-numeric: tabular-nums` on every money and
percentage value. Scale: page title 20px/600, the Patrimônio figure ~32px/600,
figure values 16px/500, labels 11–12px uppercase muted with slight tracking,
body 14px.

### Shell (`App.tsx`, `styles/shell.css`)

- **≥ 900px:** sidebar ~232px, fixed, own scroll; content scrolls, max width
  ~1100px. Sidebar: logo; wallet picker; nav links (icon + label, selected =
  `--raised` background, no pill, no border); spacer; account at the bottom.
- **< 900px:** no sidebar: it becomes the top bar (see below), and the
  bottom tab bar stays as today, restyled.
- **Content header** (one shared component, desktop and phone): the page
  name as the page's `<h1>` (Carteira, Patrimônio, …, Perfil), followed on
  wallet-scoped pages by the wallet name in muted text ("Carteira ·
  Aposentadoria"); Imposto, Perfil, help and legal show no wallet, since
  they ignore it. On the right: ocultar valores + Nova operação (on phones
  the button shows only its "+" icon). The name is a label, not a second
  picker. Perfil, the help guide and the legal page keep their own `<h1>`
  (their titles are long, and legal also renders outside the shell), so the
  header shows no title there. (Builder call.)
- **One sidebar element, two layouts.** Below 900px the `<aside>` itself
  reflows (CSS only) into the phone top bar: logo mark only (no word),
  wallet picker (long names end in "…"), avatar; its nav becomes the fixed
  bottom tab bar, as today. Nothing is rendered twice, so there is one
  picker and one account button in the DOM. (Builder call.)
- **Light/dark** keeps following the system (`prefers-color-scheme`); no
  manual toggle (that would be a new feature, out of scope).

### Wallet picker

Replace the native select with a disclosure button in the sidebar (same
pattern as `AccountMenu`: `aria-expanded`, Escape / outside click close,
focus returns): shows "Carteira" label + current name + chevron; the panel
lists Geral, each wallet (check on the selected one) and, after a rule,
"Gerenciar carteiras…". Behaviour stays as today (including resetting to
Geral when the saved wallet is gone). `WalletSelect.test.tsx` is rewritten
for the new control.

### Pages

Common treatment: `.card` loses border + background by default and becomes a
section with a heading and a top rule; tables get hairline rows, muted
headers, right-aligned tabular numbers. Dialogs: `--surface`, 1px border,
shadow, 8px radius. Alerts: left rule + muted background, no saturated
fills.

- **Carteira:** as in Decision 2. Positions table and Renda fixa card follow
  the common treatment. Welcome screen (empty account) restyled.
  - *Figure labels stay as today* ("Investido em ações", "Resultado em
    ações", …): the mockup's shorter labels were only space-saving, and the
    "em ações" says fixed income is excluded. (Builder call.)
  - *Goal line in a wallet* (`GoalCard`/`GoalProgress`): same information
    as today, re-laid out: one line with the progress bar and "1% · R$
    12.563,87 de R$ 1.000.000,00 · faltam R$ 987.436,13 · até dez/2040 (169
    meses)", the "Meta atingida" / "Prazo vencido" chips (restyled as muted
    text badges), the "atualizando…" state, and "Editar meta" / "Definir
    meta" as a text action. It may wrap to two lines on narrow screens.
    (Builder call.)
  - *Geral* keeps `WalletsCard` (every wallet with its goal progress, the
    empty state and "Criar carteira"), in the same slot the goal line takes
    in a wallet, restyled as a compact list: one row per wallet with name,
    thin bar, percentage and value, no box per wallet. Clicking a row
    selects that wallet. (Builder call: it is the only place to see all
    goals together and create a wallet from the page.)
- **Patrimônio, Rentabilidade, Proventos, Imposto (both tabs), Operações,
  Perfil, help, legal:** common treatment, same structure; headline figures
  follow the Carteira's "big number + label row" pattern where a page has
  one.
- **Login / sign-up / password reset:** centered column on `--bg`, logo
  above, no card box, solid primary button.

### Landing (`landing/LandingPage.tsx`)

Rewritten copy (Portuguese), all free, no prices:

1. Public nav: logo · Recursos · Como funciona · Segurança · Entrar ·
   Criar conta (primary).
2. Hero: a headline about having the whole B3 portfolio, returns and tax in
   one place; a lead mentioning the B3 import and DARF; Criar conta + Entrar.
   The `HeroPreview` drawing is redrawn in the new style (still "Exemplo
   ilustrativo", `aria-hidden`).
3. Recursos, grouped: *Acompanhar* (Carteira, Rentabilidade vs CDI/Ibovespa,
   Patrimônio, Proventos, Renda fixa), *Imposto* (IR mensal com DARF —
   swing trade only, never claim day trade; Declaração anual do IRPF),
   *Organizar* (Carteiras por objetivo com meta, Importação da B3,
   Operações como fonte única).
4. Como funciona: the three steps, kept.
5. Segurança/confiança: open source (MIT), each account sees only its own
   data, passwords hashed with Argon2, nothing is sold or recommended — only
   claims true of the code.
6. Final CTA and footer (Privacidade e termos).

Final copy is drafted in the implementation plan and shown to the user before
it ships.

### CSS files

`web/src/styles/`: `tokens.css`, `base.css` (reset, type, controls, tables,
alerts), `shell.css`, `dialogs.css`, and one per area (`carteira.css`,
`landing.css`, `auth.css`, `operations.css`, `tax.css`, `income.css`,
`profile.css`, `help.css`, `wallets.css`). `main.tsx` imports them in that
order; `index.css` goes away. Lazy pages may import their own file instead.

## Testing

- Existing Vitest suites keep passing; only `WalletSelect.test.tsx`, any test
  that queries the old top bar, and the landing test (if copy assertions
  exist) change.
- Visual check in the browser preview, dark and light, at 1280px and 375px,
  for every page, with a seeded demo account.

## Left to the builder

Exact spacing, the tuned grey values, icon sizes, the order in which areas
are converted, and the precise landing copy (reviewed by the user).
