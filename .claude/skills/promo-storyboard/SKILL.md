---
name: promo-storyboard
description: Use ao planejar, escrever ou revisar o roteiro/storyboard do vídeo promocional curto (30–45 s) do InvestTrack — estrutura de alta retenção com Hook (0–3 s), "show don't tell" com cortes rápidos de 2–4 s por feature (3–25 s) e CTA final limpo com logo e URL; gera a tabela de cenas que alimenta Playwright, Remotion e FFmpeg.
---

# Storyboard de promo curto e de alta retenção

O roteiro é o primeiro artefato do fluxo e a fonte dos tempos. Ordem do pipeline:

1. **promo-storyboard** (este) → `video/STORYBOARD.md` com a tabela de cenas.
2. `playwright-ui-capture` → grava as telas listadas na coluna "Captura".
3. `remotion-video` + `motion-design-ui` → monta as cenas com as durações da tabela (`timing.ts`).
4. `ffmpeg-post-production` → trilha, SFX nos frames da coluna "Áudio", export.

Antes de escrever, confirme com o usuário: duração alvo (30 ou 45 s), formatos (16:9, 9:16), público,
features prioritárias e se há trilha licenciada. Não invente features: use só o que está no app
(`web/src/landing/LandingPage.tsx` → `FEATURE_GROUPS` é a lista oficial) e marque recursos pagos (Pro) como tal.

## 1. Estrutura

| Bloco | Tempo | Função | Regra |
|---|---|---|---|
| **Hook** | 0–3 s | Parar o scroll | Dor ou promessa em ≤ 7 palavras + imagem forte do produto já no 1º segundo. Sem logo, sem "Olá". |
| **Show, don't tell** | 3–25 s (até ~38 s no corte de 45 s) | Provar | 5–7 cenas de 2–4 s, uma feature cada, mostrando a UI fazendo algo. Texto em tela só nomeia o benefício. |
| **Payoff** (opcional) | ~1.5 s antes do CTA | Fechar a promessa | Visão geral: carteira inteira, número grande de resultado. |
| **CTA** | últimos 4–6 s | Converter | Logo + 1 frase + URL `investtrack.online` (+ "Grátis" se verdade). Fundo limpo, nada se mexendo além de entrada sutil. |

Princípios de retenção:
- **Primeiro frame já é produto**, não título preto. Em feed com autoplay mudo o 1º segundo decide.
- **Muda algo a cada ~2 s** (corte, zoom, texto novo). Nenhuma cena > 4 s.
- **Mudo primeiro:** o vídeo precisa funcionar sem áudio. Todo argumento está no texto em tela.
- **Uma ideia por cena**: um benefício, uma tela, um gesto (clique/scroll/número subindo).
- **Benefício > feature**: "Seu IR do mês, calculado" e não "Módulo de apuração de IR".
- **Loop:** o último frame do CTA combinando com o primeiro do hook ajuda replays no Reels/TikTok (opcional).
- Ritmo na batida: durações múltiplas da batida da trilha (120 BPM → 0,5 s = 15 frames @30 fps).

## 2. Template da tabela de cenas

Gerar em `video/STORYBOARD.md`. Frames @30 fps; "Início" é acumulado no vídeo final.

```markdown
| # | Bloco | Início (s) | Dur (s) | Frames | Texto em tela | Visual / ação | Captura | Movimento | Áudio |
|---|-------|-----------:|--------:|-------:|---------------|---------------|---------|-----------|-------|
| 1 | Hook  | 0.0 | 3.0 | 90 | ... | ... | landscape/x@2x.png | ... | batida 1, whoosh em 2.9 s |
```

Colunas obrigatórias: texto exato (pt-BR, com acentos), o que a UI faz, arquivo de captura esperado,
movimento principal (zoom, mockup 3D, kinetic), e eventos de áudio com tempo.
Versão 9:16: mesma tabela, só a coluna "Visual" muda (mockup de celular, texto no terço superior).

## 3. Exemplo — InvestTrack, 35 s (ajustar com o usuário)

| # | Bloco | Início | Dur | Texto em tela | Visual / ação | Movimento | Áudio |
|---|---|---:|---:|---|---|---|---|
| 1 | Hook | 0.0 | 3.0 | "Sua planilha de investimentos **mente**." → "Pare de adivinhar." | Planilha bagunçada se desfaz em partículas e revela o dashboard escuro | Kinetic palavra a palavra; mockup entra com SPRING_HEAVY | Batida forte em 0.0; whoosh 2.85 s |
| 2 | Show | 3.0 | 3.5 | "Ações, FIIs, ETFs e renda fixa" | Tela Carteira com posições; scroll suave pela lista | Mockup 3D assentando de frente; drift | Whoosh no corte |
| 3 | Show | 6.5 | 3.5 | "Rentabilidade real vs. **CDI** e **Ibovespa**" | Gráfico de rentabilidade desenhando as 3 linhas | Zoom 1.6x no gráfico; número contando "+18,4%" | Clique ao trocar período |
| 4 | Show | 10.0 | 3.0 | "Proventos no automático" | Lista de proventos aparecendo | Stagger dos itens | Tick suave por item |
| 5 | Show | 13.0 | 3.5 | "Importe direto da **B3**" | Arquivo da B3 sendo importado; operações surgem | Cursor + clique + zoom no botão | Clique + whoosh |
| 6 | Show | 16.5 | 3.5 | "Carteiras por objetivo" | Carteira "Aposentadoria" com meta e prazo, barra de progresso subindo | Zoom na barra; contagem | — |
| 7 | Show | 20.0 | 4.0 | "IR mensal e **DARF** prontos" (selo **Pro**) | Tela de IR com valor do mês e DARF | Zoom no valor; kinetic | Clique; batida |
| 8 | Payoff | 24.0 | 2.0 | "Tudo num lugar só." | Pull-back: carteira inteira, mockup gira levemente | SPRING_CAMERA zoom-out | Whoosh reverso |
| 9 | CTA | 26.0 | 5.0+ | Logo · "Sua carteira, sua rentabilidade e seu imposto num lugar só." · **investtrack.online** | Fundo preto, glow azul sutil, URL com sublinhado desenhando | Entrada única, depois estático | Música resolve e faz fade-out 2 s |

(Total ~31–35 s com transições. Para 45 s: +1 cena de feature e CTA de 6 s, nunca cenas mais longas.)

Texto oficial disponível no site para reaproveitar: "Sua carteira, sua rentabilidade e seu imposto num lugar só.",
"Tudo o que a planilha não faz direito", "Pronto para ver sua carteira inteira?". Valores em tela vêm da conta demo
e devem parecer plausíveis (ex.: "R$ 48.215,30" já usado como exemplo ilustrativo na landing).

## 4. Regras de texto

- pt-BR, frases ≤ 7 palavras, sem ponto final em títulos curtos (exceto quando o ponto dá ênfase: "Pare de adivinhar.").
- Uma palavra de destaque por tela (cor `#1f6feb` ou peso 800).
- Números no formato brasileiro: `R$ 1.234,56`, `+12,3%`.
- Não prometer retorno financeiro, não dizer "recomendação de investimento", não citar corretoras/marcas de terceiros
  sem permissão (B3 só como fonte de dados, como já faz a landing). Recursos Pro sempre marcados.
- CTA: um só verbo/ação. Sem lista de redes sociais, sem QR code no 9:16 (cobre a UI do app).

## 5. Checklist do roteiro

- [ ] Hook ≤ 3 s, produto visível no 1º segundo, funciona mudo.
- [ ] Toda cena de feature tem 2–4 s e uma ação visível da UI.
- [ ] Nenhuma feature inventada; Pro marcado.
- [ ] Soma das durações bate com a duração alvo (descontando transições).
- [ ] Cada linha tem captura, movimento e evento de áudio definidos.
- [ ] CTA com logo + URL legível por ≥ 3 s.
- [ ] Usuário aprovou o roteiro **antes** de gravar capturas.
