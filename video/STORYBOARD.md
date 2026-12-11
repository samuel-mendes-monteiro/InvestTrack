# Storyboard — vídeo promocional InvestTrack

Versão 2 · 2026-12-11 · status: **aprovado (2026-12-11)** · v2: cena de carteiras por objetivo, pedida pelo usuário

| Item | Valor |
|---|---|
| Duração | **30,0 s** (900 frames @ 30 fps) |
| Formatos | `PromoLandscape` 1920x1080 · `PromoVertical` 1080x1920 |
| Ângulo | Todos os seus investimentos num lugar só |
| Público | Investidor pessoa física na B3 que hoje usa planilha ou vários apps |
| Trilha | A definir. Referência: **120 BPM** (batida = 0,5 s = 15 frames), energia média, sem voz |
| Preço | App 100 % grátis hoje: CTA diz "grátis", sem selo Pro |
| Dados em tela | Só conta demo (`web-demo`), nunca carteira real |

## Ritmo

- Hook e Payoff→CTA: transição `slide` de 15 frames (0,5 s), sobreposta às cenas.
- Entre features: **corte seco na batida** (cortes rápidos, sem transição).
- Todos os inícios de cena caem em múltiplos de 0,5 s, ou seja, na batida.
- Soma bruta: 31,0 s − 2 transições × 0,5 s = **30,0 s**.

## Cenas

| # | Bloco | Início (s) | Dur (s) | Frames | Texto em tela | Visual / ação | Captura (rota) | Movimento | Áudio |
|---|---|---:|---:|---:|---|---|---|---|---|
| 1 | Hook | 0,0 | 3,0 | 90 | "Todos os seus **investimentos**" → "num lugar só." | Frame 0 já mostra o app. Chips "Ações", "FIIs", "ETFs", "Renda fixa", "Proventos" voam de fora da tela e encaixam no mockup da Carteira | `/` carteira (PNG @2x) | Kinetic palavra a palavra (`SPRING_POP`, stagger 4f). Chips com `SPRING_SNAPPY` e stagger 3f. Mockup 3D entra com `SPRING_HEAVY` | Batida forte em 0,0. Tick leve por chip (0,6–1,4 s). Whoosh em 2,35 s, pico no corte 2,5 s |
| 2 | Show | 2,5 | 3,0 | 90 | "Preço médio e resultado de **cada ativo**" | Carteira com posições. Scroll suave pela lista, depois para numa linha com resultado verde | `/` carteira (PNG full-page @2x) | Mockup assenta de frente. Scroll no Remotion com spring. Zoom 1,6x na linha no fim | Corte seco em 5,5 |
| 3 | Show | 5,5 | 3,5 | 105 | "Uma carteira para cada **objetivo**" | Bloco Carteiras: "Aposentadoria" e "Viagem" com meta e prazo. Barra da Viagem enche até 90 % | `/` bloco Carteiras (PNG @2x, recorte) | Cards entram com stagger 4f. Barra com `SPRING_SNAPPY` (scaleX 0→0,9). Zoom 1,8x no "90%" | Tick quando a barra assenta (~7,6 s). Corte seco em 9,0 |
| 4 | Show | 9,0 | 3,5 | 105 | "Compare com o **CDI** e o Ibovespa" | Gráfico desenha as 3 linhas. Cursor clica em "1A". Número de rentabilidade conta até o valor | `/rentabilidade` (vídeo screencast + PNG do card) | Zoom 1,8x no gráfico. Contagem `Easing.out(expo)` em 24f | Clique em ~10,2 s. Corte seco em 12,5 |
| 5 | Show | 12,5 | 3,0 | 90 | "Proventos, até o que **ainda vai cair**" | Lista de dividendos, JCP e rendimentos de FII. Itens futuros destacados | `/proventos` (PNG @2x) | Itens entram com stagger 3f. Drift leve | Tick suave por item. Corte seco em 15,5 |
| 6 | Show | 15,5 | 3,5 | 105 | "Importe o extrato da **B3**" | Cursor seleciona o Excel da B3. Prévia aparece. Operações surgem na lista | `/operacoes` fluxo de importação (vídeo screencast) | Cursor curvo + clique + zoom 1,6x no botão de importar | Clique em ~16,7 s. Whoosh curto quando a lista aparece. Corte seco em 19,0 |
| 7 | Show | 19,0 | 3,5 | 105 | "IR do mês e **DARF** prontos" | Tela Imposto: mês com venda acima de R$ 20 mil, valor do imposto, DARF e vencimento | `/imposto` (PNG @2x + recorte do DARF) | Zoom 2x no valor e depois no DARF (dois focos). Kinetic no título | Clique em ~20,3 s. Batida forte no valor. Corte seco em 22,5 |
| 8 | Payoff | 22,5 | 3,0 | 90 | "Quanto você **ganhou de fato**" | Patrimônio: ganho grande contando até o valor da captura (hoje "+R$ 12.592,26"). Pull-back mostra o app inteiro | `/patrimonio` (PNG @2x) | Contagem 30f. `SPRING_CAMERA` zoom-out. Mockup gira até ~8° | Whoosh reverso em 24,85 s, pico no início do CTA |
| 9 | CTA | 25,0 | 5,0 | 150 | Logo · "Sua carteira, sua rentabilidade e seu imposto num lugar só." · **investtrack.online** · "Criar conta grátis" | Fundo preto, glow azul `#1f6feb` sutil atrás do logo. URL com sublinhado que desenha | Logo de `web/` (`LogoMark`) | Entrada única com stagger (logo → frase → URL → botão). Estático a partir de ~26,5 s | Música resolve. Fade-out de 2 s de 28,0 a 30,0 |

## Versão 9:16 (o que muda)

**Sem a cena 7 (IR e DARF).** Os 3,5 s dela vão para as outras cenas, em meias batidas (0,5 s), e o total continua 30 s. A Importação fica com 3,5 s porque, a 2x, o screencast vertical não tem mais material. A fonte de verdade é `src/lib/timing.ts`.

| # | Cena | Início (s) | Dur (s) | Δ vs 16:9 |
|---|---|---:|---:|---:|
| 1 | Hook | 0,0 | 3,0 | — |
| 2 | Carteira | 2,5 | 3,5 | +0,5 |
| 3 | Carteiras por objetivo | 6,0 | 4,5 | +1,0 |
| 4 | Rentabilidade | 10,5 | 4,0 | +0,5 |
| 5 | Proventos | 14,5 | 3,5 | +0,5 |
| 6 | Importar | 18,0 | 3,5 | — |
| 8 | Payoff | 21,5 | 3,5 | +0,5 |
| 9 | CTA | 24,5 | 5,5 | +0,5 |

| # | Ajuste vertical |
|---|---|
| Todas | Captura em layout mobile 360x640 @3x (`captures/vertical/`). Mockup de celular. Texto no terço superior. Safe area de 250 px no topo e na base |
| 1 | Chips caem de cima em coluna, não pelas laterais |
| 3 | Cards das carteiras empilhados, barra ocupa a largura |
| 4 | Gráfico ocupa a largura; zoom máximo 1,6x |
| 9 | Frase do CTA quebra em 3 linhas. Sem botão, só URL grande |

## Capturas necessárias (para `playwright-ui-capture`)

| Arquivo | Rota | Tipo | Observação |
|---|---|---|---|
| `carteira@2x.png` | `/` | PNG viewport + full-page | Carteira demo com ações, FIIs, ETF e renda fixa |
| `carteiras@2x.png` | `/` (bloco Carteiras) | PNG recorte | Aposentadoria 8 %, Viagem 90 % |
| `rentabilidade.mp4` + `rentabilidade-card@2x.png` | `/rentabilidade` | Screencast + PNG | Gravar clique em "1A" |
| `proventos@2x.png` | `/proventos` | PNG | Ter proventos futuros na demo |
| `importar-b3.mp4` | `/operacoes` | Screencast | Usar extrato B3 **fictício** |
| `imposto@2x.png`, `darf@2x.png` | `/imposto` | PNG + recorte | Mês demo com venda acima de R$ 20 mil em ações |
| `patrimonio@2x.png` | `/patrimonio` | PNG | Ganho e patrimônio mudam com a cotação do dia: usar o valor da captura |

## Dados demo (seed)

Conta própria do vídeo, num banco separado (`video/promo.db`, fora do git). Seed: [`video/seed/promo_seed.py`](seed/promo_seed.py).

```bash
DATABASE_URL=sqlite:///video/promo.db .venv/bin/python video/seed/promo_seed.py
DATABASE_URL=sqlite:///video/promo.db .venv/bin/uvicorn investtrack.api:app --port 8011
```

Front: config `web-promo` do `.claude/launch.json` (porta 5175, API na 8011). Login no próprio seed.

Conferido em 2026-12-11:
- Carteira: 9 ativos (ações, FIIs, ETFs) + CDB, LCI e LCA.
- Proventos: R$ 459,88 a receber, 12 pagamentos (FIIs em 14/12, PETR4 em 21 e 23/12).
- Imposto: nov/2026 com R$ 21.516,80 em vendas de ações, DARF R$ 961,39 a pagar, vence 31/12.
- Patrimônio: R$ 62.479,74, ganho de +R$ 12.592,26 desde jan/2025.
- Carteiras: Aposentadoria R$ 42,4 mil de R$ 500 mil (8 %, até jan/2050); Viagem R$ 13,5 mil de R$ 15 mil (90 %, até jul/2027).
- Rentabilidade 1A: carteira +7,3 %, CDI +14,1 %, Ibovespa +4,1 %.
- Extrato fictício para a cena 6: `video/seed/extrato-b3-demo.xlsx` (3 compras de dezembro que não estão no seed).

## Checklist

- [x] Hook ≤ 3 s, produto visível no 1º frame, funciona mudo
- [x] Cenas de feature com 3–4 s, cada uma com ação visível da UI
- [x] Só features que estão em `FEATURE_GROUPS`. Nenhum selo Pro, porque o app é grátis
- [x] Soma bate: 30,0 s
- [x] Cada linha tem captura, movimento e áudio
- [x] CTA com URL legível por ≥ 3 s (25,5–30,0)
- [x] **Aprovado pelo usuário** (2026-12-11)
