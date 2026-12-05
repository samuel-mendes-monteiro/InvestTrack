# Frontend Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the whole web app (logged-in pages, landing, auth screens) a sober monochrome look with a left sidebar, without changing the charts or what any page computes.

**Architecture:** Plain CSS, rewritten in place. `web/src/index.css` is first split verbatim into `web/src/styles/*.css`, then each file is rewritten on new tokens. The top bar in `App.tsx` becomes a `Sidebar` (which reflows into the phone top bar by CSS) plus a shared `ContentHeader`. The wallet `<select>` becomes a disclosure `WalletPicker`. The landing gets new copy.

**Tech Stack:** React 19, TypeScript, Vite, Vitest + Testing Library, Recharts, plain CSS, `@fontsource-variable/inter` (new).

**Spec:** `docs/superpowers/specs/2026-12-05-frontend-redesign-design.md`

## Global Constraints

- Charts unchanged: series colours, legends, period buttons, "Incluir proventos" switch. The Carteira line stays blue via `--chart-1` (`#0969da` light / `#4493f8` dark). Distribution's hard-coded palette is untouched.
- Monochrome: colour only for `--positive`/`--negative` and inside charts. No gradients, no glow, no pill shapes except the avatar; shadow only on menus and dialogs.
- Radius 6px controls, 8px panels. Focus ring: 2px `--text` outline with offset.
- Contrast: body and muted text ≥ 4.5:1 on `--bg`, in both modes.
- `font-variant-numeric: tabular-nums` on every money and percentage value.
- Light/dark follows `prefers-color-scheme` only; no toggle.
- No route, API or computed-value changes. Figure labels and help texts stay word for word.
- Landing: everything free, no prices, nothing the app doesn't do (IR is swing trade only, never mention day trade).
- Code, comments and commits in English; UI copy in Portuguese.
- Work on branch `feature/redesign`, cut from `dev`.

## Review Focus

1. **Long wallet names** (e.g. "Reserva de emergência para a casa nova") in the picker button, the phone top bar at 375px and the content header: they end in "…" and never push the avatar off screen. Pinned in Task 4 (CSS `text-overflow` + the 375px visual check).
2. **"Ocultar valores" on**: every restyled figure, the goal line and the wallets list still show the masked value, never the number. Pinned in Task 6 (test with hidden values).
3. **Keyboard use of the new picker**: Tab reaches it, Enter opens, Tab moves through the options, Escape closes and returns focus. Pinned in Task 3.
4. **The light theme**: every page is checked in light as well as dark; a grey that works on black can vanish on white. Pinned in Task 10's checklist.
5. **A wallet deleted elsewhere while selected** still falls back to Geral with the new picker. Pinned in Task 3 (existing test kept).

---

### Task 1: Split `index.css` into `styles/` with no visual change

**Files:**
- Create: `web/src/styles/{tokens,base,shell,dialogs,carteira,landing,auth,profile,help,operations,tax,wallets}.css`
- Modify: `web/src/main.tsx` (imports)
- Delete: `web/src/index.css`

- [ ] **Step 1:** `git switch dev && git switch -c feature/redesign`.
- [ ] **Step 2:** Move each section of `index.css` (headers at lines 44, 181, 598, 897, 1073, 1340, 1581, 1688, 1874, 2016, 2050, 2144, 2287) byte for byte into its file: `:root` + dark block → `tokens.css`; base controls → `base.css`; app layout + Navigation → `shell.css`; Confirm dialog + any `.modal` rules → `dialogs.css`; Carteira + Welcome → `carteira.css`; Landing → `landing.css`; Profile + Danger zone → `profile.css`; Help → `help.css`; Operações → `operations.css`; Declaração anual → `tax.css`; Carteiras com meta → `wallets.css`. Rules for the login screen (`.narrow`, `.tabs`, `.brand-link` if not landing-only) → `auth.css`. Keep the original order inside each file; `@media` blocks go with the section they follow.
- [ ] **Step 3:** In `main.tsx` replace `import './index.css'` with imports in this order: tokens, base, shell, dialogs, carteira, wallets, operations, tax, profile, help, landing, auth. Add `import '@fontsource-variable/inter'` only in Task 2.
- [ ] **Step 4:** Verify nothing was lost: `cat web/src/styles/*.css | wc -l` is within a few lines of 2378 (blank lines between files), and `grep -c '{' ` over all new files equals the count for the old file (`git show HEAD:web/src/index.css | grep -c '{'`).
- [ ] **Step 5:** `npm --prefix web run typecheck && npm --prefix web test && npm --prefix web run build`. Expected: all pass. Open the `web` preview, Carteira and landing look exactly as before (a cascade-order slip shows up here; fix by moving the rule, not by adding `!important`).
- [ ] **Step 6:** Commit `Split the stylesheet into one file per area`.

### Task 2: Monochrome tokens, Inter, and charts on `--chart-1`

**Files:**
- Modify: `web/src/styles/tokens.css`, `web/src/styles/base.css`, `web/package.json`, `web/src/main.tsx`
- Modify: `web/src/performance/PerformanceChart.tsx:9,60-61,96`, `web/src/networth/NetWorthChart.tsx:126-127,159`, `web/src/income/MonthlyChart.tsx:7`, `web/src/components/Icons.tsx:120`

**Interfaces:**
- Produces: CSS custom properties `--bg --surface --raised --border --text --muted --primary --on-primary --positive --negative --chart-1`, used by every later task. `--accent` is deleted at the end of Task 9 once `grep -r "var(--accent)" web/src` is empty; until then alias it: `--accent: var(--primary)`.

- [ ] **Step 1:** `npm --prefix web install @fontsource-variable/inter`; import it first in `main.tsx`.
- [ ] **Step 2:** Rewrite `tokens.css` with the spec's values. Dark: `--bg #000; --surface #0a0a0a; --raised #111; --border #222; --text #ededed; --muted #8f8f8f; --primary #ededed; --on-primary #000; --positive #3fb950; --negative #f85149; --chart-1 #4493f8`. Light: `--bg #fff; --surface #fafafa; --raised #f0f0f0; --border #e8e8e8; --text #111; --muted #6f6f6f; --primary #111; --on-primary #fff; --positive #1a7f37; --negative #cf222e; --chart-1 #0969da`. Also `--radius: 6px; --radius-panel: 8px; --shadow-float` (menus/dialogs only), and `font: 14px/1.5 'Inter Variable', system-ui, sans-serif` on `:root`. Drop `--shadow` usages outside floating elements as you meet them.
- [ ] **Step 3:** In the three charts replace `var(--accent)` with `var(--chart-1)`; nothing else in chart files changes. In `LogoMark` the rect becomes `fill="var(--text)"` and the path `stroke="var(--bg)"`.
- [ ] **Step 4:** In `base.css`: `button.primary` = `--primary` background / `--on-primary` text; plain buttons = transparent with 1px `--border`; `.link` buttons and `a` = `--text`, underline on hover, `--muted` when secondary; `:focus-visible { outline: 2px solid var(--text); outline-offset: 2px }`; `.num, .metric-value, td.num` get `tabular-nums`.
- [ ] **Step 5:** Verify: `grep -rn "var(--accent)" web/src --include=*.tsx` → no chart file listed. Run typecheck + tests + build. In the preview, the Rentabilidade chart's Carteira line is still blue in dark and light.
- [ ] **Step 6:** Commit `Move to monochrome tokens and Inter; keep the charts' blue`.

### Task 3: `WalletPicker` disclosure replaces the wallet `<select>`

**Files:**
- Create: `web/src/wallets/WalletPicker.tsx`, `web/src/wallets/WalletPicker.test.tsx`
- Delete: `web/src/wallets/WalletSelect.tsx`, `web/src/wallets/WalletSelect.test.tsx`
- Modify: `web/src/styles/wallets.css`

**Interfaces:**
- Consumes: `useWalletNames()`, `useSelectedWallet()`, `selectWallet(id: number | null)`.
- Produces: `export function WalletPicker({ onManage }: { onManage: () => void }): JSX.Element` — used by `Sidebar` in Task 4.

Behaviour: a `<button aria-expanded aria-controls aria-label="Carteira: {name}">` showing a small "Carteira" label, the current name ("Geral" for null) and a chevron. The panel (same disclosure pattern as `auth/AccountMenu.tsx`: outside pointerdown and Escape close it, Escape returns focus to the button) lists Geral and each wallet as buttons with `aria-pressed` on the selected one, a separator, then "Gerenciar carteiras…". Choosing closes the panel. Keep the effect from `WalletSelect` that falls back to Geral when the saved id is gone.

- [ ] **Step 1: Write the failing tests** in `WalletPicker.test.tsx`, porting the four tests of `WalletSelect.test.tsx` (same `Harness`, same fake API) with clicks instead of `selectOptions`:
  - `sends the selected wallet and keeps caches apart`: click `button {name: /^Carteira: Geral/}`, click `button {name: 'Aposentadoria'}` → second `/api/portfolio` call has `wallet=3`; open again, click `Geral` → `selecionada` reads `null` and the last call has no `wallet`.
  - `asks only for the names, without valuing the wallets`: unchanged assertions (`progress=false`), waiting on the button text instead of an option.
  - `falls back to Geral when the saved wallet is gone`: unchanged.
  - `"Gerenciar carteiras…" asks to manage and keeps the selection`: start with wallet 3, open, click it → `managed === 1`, `selecionada` reads `3`, panel closed.
  - New `the panel works from the keyboard`: `user.tab()` focuses the picker; `{Enter}` opens (`aria-expanded="true"`); `user.tab()` focuses `Geral`; `{Escape}` closes and the picker has focus.
  - New `marks the selected wallet`: with wallet 4, open → `button {name: 'Viagem'}` has `aria-pressed="true"`, `Geral` has `"false"`.
- [ ] **Step 2:** `npm --prefix web test -- WalletPicker` → FAIL (module missing).
- [ ] **Step 3:** Implement `WalletPicker`; style it in `wallets.css` (button full width of the sidebar, name with `overflow:hidden; text-overflow:ellipsis; white-space:nowrap`, panel `--surface` + `--shadow-float` + 8px radius).
- [ ] **Step 4:** Tests pass. Delete `WalletSelect.*`; App.tsx still imports it until Task 4, so in this task swap the import in `App.tsx` to `WalletPicker` (it renders in the old top bar for now).
- [ ] **Step 5:** typecheck + full test run pass. Commit `Replace the wallet select with a picker panel`.

### Task 4: Sidebar shell and content header

**Files:**
- Create: `web/src/shell/Sidebar.tsx`, `web/src/shell/ContentHeader.tsx`, `web/src/shell/pages.tsx`, `web/src/shell/Shell.test.tsx`
- Modify: `web/src/App.tsx` (Shell), `web/src/auth/AccountMenu.tsx` (show e-mail next to the avatar on desktop, open upward), `web/src/styles/shell.css`

**Interfaces:**
- Consumes: `WalletPicker` (Task 3), `AccountMenu`, `toggleHideValues`/`useHideValues`, `useWalletNames`, `useSelectedWallet`.
- Produces:
  - `pages.tsx`: `export type Page = { path: string; label: string; icon: ReactNode; element: ReactNode; walletScoped: boolean }` and `export const PAGES: Page[]` (moved from App.tsx; `walletScoped` false only for `/imposto`).
  - `Sidebar({ onManage, email, onLogout, leaving })`: `<aside className="sidebar">` with brand (`LogoMark` + `<span className="brand-word">InvestTrack</span>`), `WalletPicker`, `<nav className="app-nav" aria-label="Áreas">` of `PAGES`, spacer, `AccountMenu`.
  - `ContentHeader({ onCreate })`: reads the route with `useLocation`; finds the page in `PAGES`; when found renders `<h1>{label}</h1>` plus, if `walletScoped` and a wallet is selected, `<span className="muted">· {walletName}</span>`; when not found (Perfil, help, legal) renders no title. Right side: the hide-values toggle (same aria as today) and `button.primary.new-operation` (`PlusIcon` + `<span>Nova operação</span>`, the span hidden < 900px).

Layout: `.app { display:grid; grid-template-columns: 232px 1fr }`, sidebar sticky full height with its own scroll; content column max-width 1100px. Below 900px: `.app` is a single column; `.sidebar` becomes a sticky top bar (`display:flex; align-items:center`), `.brand-word` hidden, `.app-nav` fixed to the bottom as today's tab bar, spacer collapses, `AccountMenu` stays at the right of the bar and its panel opens downward.

- [ ] **Step 1: Write the failing tests** in `Shell.test.tsx` (render `<App />` with `ME` like `App.test.tsx`):
  - `the header names the page`: at `/rentabilidade` → `heading {level: 1, name: 'Rentabilidade'}`.
  - `the header shows the selected wallet on wallet pages`: wallets `[{id:3,name:'Aposentadoria',…}]`, `wallet: 3`, path `/` → header text contains `Carteira` and `· Aposentadoria`.
  - `Imposto ignores the wallet`: same setup at `/imposto` → h1 `Imposto`, `queryByText('· Aposentadoria')` null.
  - `Perfil keeps its own title`: at `/perfil` → exactly one `heading {level:1}`, named `Perfil`.
  - `one picker and one account button`: `getAllByRole('button', {name: /^Carteira:/})` length 1; `getAllByRole('button', {name: 'Conta de ana@example.com'})` length 1.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement; remove the old `<header className="topbar">` (none of the six area pages renders its own `<h1>` today, so nothing else to remove). Keep the `Shell` cleanup effect and logout as they are.
- [ ] **Step 4:** New tests and all `App.test.tsx` account-menu tests pass (labels unchanged).
- [ ] **Step 5:** Visual check in the preview at 1280px and 375px, dark and light: sidebar, selected nav item on `--raised`, bottom tab bar on phone, and a wallet renamed to "Reserva de emergência para a casa nova" truncates in the picker and header without moving the avatar.
- [ ] **Step 6:** Commit `Move navigation to a sidebar with a shared page header`.

### Task 5: Common treatment — sections, tables, alerts, dialogs

**Files:**
- Modify: `web/src/styles/base.css`, `web/src/styles/dialogs.css`

- [ ] **Step 1:** `.card`: no background, no border, no shadow, no radius; `border-top: 1px solid var(--border); padding-top: 16px`. `.card-head h2`: 15px/600. Tables: header cells 12px uppercase `--muted`, rows separated by 1px `--border`, numeric cells right-aligned + tabular. `.alert`: 3px left rule (`--muted`, `--negative` for error, `--text` for warning) on `--surface`, no saturated fill. `.chip.positive/.negative`: text colour only, 1px border in the same colour at 40% (`color-mix`), radius 4px. Modal/Confirm: `--surface`, 1px `--border`, `--shadow-float`, 8px radius; backdrop `rgb(0 0 0 / .6)`.
- [ ] **Step 2:** Full test run passes (CSS only). Visual check of Operações (table + Nova operação dialog) and a Confirm dialog in both themes.
- [ ] **Step 3:** Commit `Drop card boxes for ruled sections and quieter tables and alerts`.

### Task 6: Carteira page

**Files:**
- Modify: `web/src/components/Metric.tsx` (no API change), `web/src/portfolio/PortfolioPage.tsx`, `web/src/wallets/GoalCard.tsx`, `web/src/wallets/WalletsCard.tsx`, `web/src/styles/carteira.css`, `web/src/styles/wallets.css`
- Test: `web/src/portfolio/PortfolioPage.test.tsx`, `web/src/wallets/WalletsCard.test.tsx`

Target structure, top to bottom: Patrimônio (`Metric hero`: label, ~32px value, detail line) → `.metrics` as one row of plain label/value pairs with dividers of whitespace (wraps to 2×2 below 640px) → goal slot (`GoalCard` in a wallet, `WalletsCard` in Geral) → rule → `.portfolio-top` grid: `ReturnChart` (2fr) | Distribuição (1fr), stacking below 960px → the rest as today. Move the goal slot below the figures (today it is above); everything else keeps its order. `.metric-hero` loses background, gradient, border and glow.

`GoalCard` becomes one line (wrapping on narrow screens): bar (flex 1, 4px, `--text` fill) · percent · "R$ X de R$ Y · faltam R$ Z" · deadline text · chips · "Editar meta"/"Definir meta" as `button.link`. Its heading stays (`Meta de {name}` / `{name}`) but as a small `--muted` label so the section keeps its accessible name. `WalletsCard`: rows `name | bar | percent | value`, hairline separators, whole row is the button; empty state and "Gerenciar"/"Criar carteira" unchanged.

- [ ] **Step 1: Write a guard test** in `WalletsCard.test.tsx`: `the goal line keeps every fact` — wallet `{goal_amount:'1000000.00', current:'12563.87', left:'987436.13', progress:'0.0126', goal_month:'2040-12', reached:false, past_deadline:false}` rendered via `GoalCard` → text has `R$ 12.563,87 de R$ 1.000.000,00`, `faltam R$ 987.436,13`, the deadline text from `deadlineText`, and a `progressbar` named `Progresso de …`. This passes today; it guards the rewrite — run it, see it PASS, then continue.
- [ ] **Step 2: Write a guard test** `hidden values stay hidden in the goal line`: with `toggleHideValues()` on (turn it off again in `afterEach`), the same render shows no `12.563,87` and no `1.000.000,00`, and shows `•••••` (the `DOTS` from `privacy.ts`). Passes today too; it guards the rewrite.
- [ ] **Step 3:** Restructure `PortfolioPage` (move `{goal}` below `.metrics`) and `GoalCard`/`WalletsCard` markup; restyle in `carteira.css`/`wallets.css`.
- [ ] **Step 4:** `npm --prefix web test` → all pass, including existing `PortfolioPage.test.tsx` and `WalletsCard.test.tsx`.
- [ ] **Step 5:** Visual check with the demo account (Geral and a wallet with a goal), 1280px/375px, dark/light, values hidden and shown.
- [ ] **Step 6:** Commit `Lay out the Carteira as one figure band with the goal under it`.

### Task 7: Remaining logged-in pages

**Files:**
- Modify: `web/src/styles/{carteira,operations,tax,profile,help}.css`, plus any page-level class in `networth/`, `performance/`, `income/`, `tax/`, `operations/`, `profile/`, `help/`, `legal/`, `fixed-income/`, `portfolio/Welcome.tsx` only when a box can't be removed with CSS alone.

- [ ] **Step 1:** Patrimônio and Rentabilidade: their headline figure uses the Carteira's "label + big number + detail" pattern (no hero box). Proventos, Imposto (both tabs, incl. `TaxMonthDetail`, `CnpjDialog`, `OpeningBalanceDialog`, `CopyButton`), Operações (incl. `StockEvents`, `ImportDialog`), Perfil (incl. danger zone: `--negative` rule and text, no red fill), help guide, legal page, Welcome, Renda fixa card: Task 5's common treatment; remove leftover borders/gradients/blue.
- [ ] **Step 2:** `grep -rn "gradient\|box-shadow" web/src/styles` → only `--shadow-float` uses in dialogs/menus remain.
- [ ] **Step 3:** Full test run passes. Visual check of each page, 1280px dark and light; Imposto and Operações also at 375px (wide tables scroll horizontally inside their section, not the page).
- [ ] **Step 4:** Commit `Restyle the remaining pages`.

### Task 8: Auth screens

**Files:**
- Modify: `web/src/auth/LoginPage.tsx`, `web/src/auth/PasswordReset.tsx` (markup only if needed), `web/src/styles/auth.css`

- [ ] **Step 1:** Centered column (max 360px) on `--bg`, logo + word above, no card box; tabs Entrar/Criar conta as underlined text tabs (selected: `--text` 2px underline); full-width `button.primary`; field labels as today.
- [ ] **Step 2:** `App.test.tsx` login/sign-up tests and `PasswordReset.test.tsx` pass unchanged.
- [ ] **Step 3:** Visual check `/entrar`, `/criar-conta`, `/esqueci-senha`, `/redefinir-senha` at 1280px/375px, both themes.
- [ ] **Step 4:** Commit `Restyle login, sign-up and password reset`.

### Task 9: Landing page rewrite

**Files:**
- Modify: `web/src/landing/LandingPage.tsx`, `web/src/styles/landing.css`, `web/src/App.test.tsx:28,60`
- Create: `web/src/landing/LandingPage.test.tsx`

Draft copy (the user reviews it before this task ships — show it, apply their edits):

- Nav: Recursos · Como funciona · Segurança · Entrar · **Criar conta**
- Eyebrow: "Ações, FIIs, ETFs e renda fixa da B3"
- H1: **"Sua carteira, sua rentabilidade e seu imposto num lugar só."**
- Lead: "Importe o extrato da B3 e veja posição, rentabilidade contra o CDI e o Ibovespa, proventos e o imposto do mês com o DARF pronto. Grátis."
- Buttons: **Criar conta grátis** · Entrar
- Recursos, three groups:
  - *Acompanhar* — **Carteira**: posição, preço médio com taxas e resultado de cada ativo, ajustados para desdobramentos, grupamentos e bonificações. **Rentabilidade**: retorno ponderado pelo tempo, lado a lado com o CDI e o Ibovespa. **Patrimônio**: quanto você ganhou de fato, descontado o dinheiro que colocou. **Proventos**: dividendos, JCP e rendimentos de FIIs calculados a partir do que a B3 publica, inclusive o que ainda vai cair. **Renda fixa**: CDB, LCI e LCA em % do CDI, prefixados ou IPCA+, com IOF e IR regressivo calculados todo dia.
  - *Imposto* — **IR mensal com DARF**: o imposto das vendas de cada mês em operações comuns, com isenção de R$ 20 mil em ações, prejuízo a compensar e o DARF com código e vencimento. **Declaração anual**: bens e direitos, rendimentos isentos e tributáveis prontos para copiar para o programa do IRPF.
  - *Organizar* — **Carteiras por objetivo**: separe aposentadoria, viagem ou reserva, cada uma com meta e prazo. **Importação da B3**: traga as operações do extrato de negociação em Excel, com prévia e sem duplicar nada. **Operações como fonte única**: corrigiu uma operação antiga, tudo se recalcula.
- Como funciona: the three current steps, unchanged.
- Segurança (`id="seguranca"`): "Código aberto, licença MIT: qualquer pessoa pode ler como cada número é calculado." · "Cada conta vê só os próprios dados." · "Senhas guardadas com Argon2, nunca em texto." · "Não vendemos seus dados nem recomendamos investimentos."
- CTA: "Pronto para ver sua carteira inteira?" · **Criar conta grátis**
- Footer as today.

Verify every factual claim against the code before shipping (IR 20k exemption for stocks, DARF code/due date present on `/imposto`, declaration sections present in `DeclarationTab`, Argon2 in `investtrack/auth.py`, license file is MIT). Drop any claim that isn't true.

- [ ] **Step 1: Write the failing tests** in `LandingPage.test.tsx`: `the hero names tax`: `heading {level:1, name: /imposto num lugar só/}`; `sells what the app does today`: headings `IR mensal com DARF`, `Declaração anual`, `Carteiras por objetivo` exist; `shows no price`: `queryByText(/\/ano|por ano|por mês|\bplano\b|R\$\s?99/i)` is null and `queryByText(/day trade/i)` is null (plain R$ values exist inside the `aria-hidden` preview, so don't match every `R$`). Update `App.test.tsx:28,60` regex from `/numa carteira só/` to `/num lugar só/`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Rewrite the component (keep `HeroPreview`, redrawn in the new style, still `aria-hidden` with "Exemplo ilustrativo"). Style `landing.css`: big type, generous whitespace, groups as three columns ≥ 900px, no cards.
- [ ] **Step 4:** All tests pass. Remove the `--accent` alias if `grep -rn "var(--accent)" web/src` is empty.
- [ ] **Step 5:** Visual check at 1440px, 1280px, 375px, both themes.
- [ ] **Step 6:** Commit `Rewrite the landing page around what the app does today`.

### Task 10: Final verification

- [ ] **Step 1:** `npm --prefix web run lint && npm --prefix web run typecheck && npm --prefix web test && npm --prefix web run build` → all pass.
- [ ] **Step 2:** Demo run: `python -m investtrack.demo` (prints login), API on :8010, preview `web-demo`. For every route in `PAGES` + `/perfil`, `/ajuda/importar-b3`, `/privacidade`, the landing and the four auth routes: screenshot at 1280px and 375px, dark and light. Checklist per screen: no blue outside charts and focus states, no gradient, no boxed card, numbers aligned, long wallet name truncates, values hidden works.
- [ ] **Step 3:** Contrast spot check with the browser's computed colours: `--muted` on `--bg` ≥ 4.5:1 in both themes (adjust the grey, not the rule).
- [ ] **Step 4:** Add `.superpowers/` to the root `.gitignore`. Commit `Ignore brainstorming mockups`.
