---
name: remotion-video
description: Use ao criar, editar ou renderizar o vídeo promocional do InvestTrack em Remotion (React/TypeScript) — composições, cenas, useCurrentFrame, spring, interpolate, Sequence/Series/TransitionSeries, fontes, áudio e comandos de render (16:9 e 9:16). Para detalhes de API além deste resumo, carregue a skill oficial remotion-best-practices.
---

# Remotion — vídeo promocional do InvestTrack

Skill de projeto. Resume as regras que valem para o promo. A referência oficial completa está em
`.claude/skills/remotion-best-practices/` (instalada via `npx skills add remotion-dev/skills`):
carregue `remotion-create`, `remotion-markup`, `remotion-render` e `remotion-saas` de lá quando precisar de mais detalhe.

Skills irmãs: `promo-storyboard` (roteiro e tempos), `motion-design-ui` (direção de arte),
`playwright-ui-capture` (gravar o site), `ffmpeg-post-production` (export final e áudio).

## 1. Onde o projeto vive

- Pasta própria na raiz: `video/` (fora de `web/`, que é o app Vite). Não misture dependências.
- Criar: `npx create-video@latest video --blank` (TypeScript, sem Tailwind, a menos que o usuário peça).
- Estrutura:

```
video/
  src/
    index.ts            # registerRoot(RemotionRoot)
    Root.tsx            # <Composition> para cada formato
    Promo.tsx           # orquestra as cenas (TransitionSeries)
    scenes/             # uma cena por arquivo: Hook.tsx, FeatureX.tsx, Cta.tsx
    components/         # BrowserMockup, Cursor, KineticText, ZoomFocus, PhoneMockup
    lib/
      timing.ts         # durações em frames, FPS, helpers sec()
      springs.ts        # presets de spring (ver motion-design-ui)
      theme.ts          # cores/fonte do site
  public/
    captures/           # saídas do Playwright (mp4/png)
    audio/              # trilha + sfx
```

## 2. Composições (16:9 e 9:16)

Um único `Promo` parametrizado por formato. Nunca duplique cenas para o vertical; adapte o layout via props.

```tsx
// Root.tsx
import {Composition} from 'remotion';
import {Promo, promoSchema} from './Promo';
import {FPS, TOTAL_FRAMES} from './lib/timing';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="PromoLandscape" component={Promo} schema={promoSchema}
      width={1920} height={1080} fps={FPS} durationInFrames={TOTAL_FRAMES}
      defaultProps={{format: 'landscape' as const}} />
    <Composition id="PromoVertical" component={Promo} schema={promoSchema}
      width={1080} height={1920} fps={FPS} durationInFrames={TOTAL_FRAMES}
      defaultProps={{format: 'vertical' as const}} />
  </>
);
```

- FPS: **30** (padrão redes sociais). Use 60 só se o usuário pedir; dobra render e tamanho.
- Props com schema `zod` (`@remotion/zod-types` se precisar de cor) para editar no Studio.
- Duração total derivada das cenas em `timing.ts`, nunca um número solto.

```ts
// lib/timing.ts
export const FPS = 30;
export const sec = (s: number) => Math.round(s * FPS);
export const SCENES = {hook: sec(3), feature1: sec(4), feature2: sec(3.5), /* ... */ cta: sec(5)};
export const TRANSITION = sec(0.4);
export const TOTAL_FRAMES =
  Object.values(SCENES).reduce((a, b) => a + b, 0) - TRANSITION * (Object.keys(SCENES).length - 1);
```

## 3. Regras de animação (inegociáveis)

1. **Toda animação deriva de `useCurrentFrame()`.** Proibido: CSS `transition`/`animation`, `setTimeout`,
   `requestAnimationFrame`, `Date.now()`, bibliotecas que animam sozinhas (framer-motion em modo automático).
   Elas não são determinísticas e quebram no render.
2. **Movimento = `spring()`.** `interpolate()` serve para mapear o progresso de uma spring para valores
   (px, graus, escala) ou para opacidade com easing. Nunca `interpolate` linear para movimento (ver `motion-design-ui`).
3. **Sempre `extrapolateLeft/Right: 'clamp'`** em `interpolate`, salvo quando extrapolar é intencional.
4. Frame é local à `<Sequence>`: dentro de uma cena, `useCurrentFrame()` começa em 0.
5. Nada de `Math.random()`: use `random('seed')` de `remotion`.

```tsx
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig, Easing} from 'remotion';
import {SPRING_SNAPPY} from '../lib/springs';

export const Title: React.FC<{text: string; delay?: number}> = ({text, delay = 0}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();

  const enter = spring({frame, fps, delay, config: SPRING_SNAPPY});   // 0 → ~1.05 → 1
  const y = interpolate(enter, [0, 1], [60, 0]);                      // mapeia progresso, não tempo
  const opacity = interpolate(frame - delay, [0, 8], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
  });

  return <h1 style={{transform: `translateY(${y}px) scale(${0.9 + 0.1 * enter})`, opacity}}>{text}</h1>;
};
```

Saída de cena: spring com `durationInFrames` e valor invertido.

```ts
const {durationInFrames} = useVideoConfig();
const exit = spring({frame, fps, delay: durationInFrames - 12, durationInFrames: 12, config: {damping: 200}});
const opacity = 1 - exit;
```

## 4. Sequenciamento

- `<Series>` para cenas encadeadas sem sobreposição.
- `<TransitionSeries>` (`@remotion/transitions`) para cortes com transição. Preferido no promo:

```tsx
import {TransitionSeries, springTiming} from '@remotion/transitions';
import {slide} from '@remotion/transitions/slide';
import {fade} from '@remotion/transitions/fade';

<TransitionSeries>
  <TransitionSeries.Sequence durationInFrames={SCENES.hook}><Hook format={format} /></TransitionSeries.Sequence>
  <TransitionSeries.Transition presentation={slide({direction: 'from-right'})}
    timing={springTiming({config: {damping: 200}, durationInFrames: TRANSITION})} />
  <TransitionSeries.Sequence durationInFrames={SCENES.feature1}><Feature1 format={format} /></TransitionSeries.Sequence>
  {/* ... */}
</TransitionSeries>
```

- `<Sequence from={x} durationInFrames={y}>` para elementos dentro da cena (legenda que entra no frame 20).
  Adicione `premountFor={fps}` quando o filho carrega vídeo/imagem, para não piscar.
- Cada cena dura 2–4 s (ver `promo-storyboard`). Cena > 4 s precisa de justificativa.

## 5. Mídia

- Arquivos em `video/public/`, referenciados com `staticFile('captures/dashboard.mp4')`.
- Vídeo: `<OffthreadVideo>` (render frame-exato) ou `<Video>` de `@remotion/media`. Use `muted` em capturas de tela.
  Para acelerar: `playbackRate={1.5}`. Para cortar: `trimBefore`/`trimAfter` (em frames).
- Imagem: `<Img src={staticFile(...)} />` (espera carregar). Nunca `<img>` nu.
- Áudio: `<Audio src={staticFile('audio/track.mp3')} volume={(f) => ...} />`; SFX dentro de `<Sequence from={frameDoClique}>`.
  Mixagem fina e loudness final ficam no FFmpeg (`ffmpeg-post-production`); no Remotion só posicione.
- Fonte do site: Inter. Use `@remotion/google-fonts/Inter` (`loadFont()` no topo do módulo) para garantir carga antes do render.

## 6. Tema (espelha `web/src/styles/tokens.css`)

```ts
// lib/theme.ts — modo escuro do site (fica melhor em vídeo)
export const theme = {
  bg: '#000000', surface: '#0a0a0a', raised: '#161616', border: '#262626',
  text: '#ededed', muted: '#8f8f8f', primary: '#1f6feb',
  positive: '#3fb950', negative: '#f85149', warning: '#d29922',
  font: 'Inter, system-ui, sans-serif',
};
```

Confira `tokens.css` antes de usar: se mudou, atualize aqui.

## 7. Layout responsivo ao formato

```tsx
const {width, height} = useVideoConfig();
const vertical = height > width;
const mockupWidth = vertical ? width * 0.9 : width * 0.72;
const titleSize = vertical ? 84 : 72;
```

- Vertical: texto no terço superior, mockup de celular no centro, safe area de 250 px em cima e embaixo
  (UI do Instagram/TikTok cobre essas faixas).
- Horizontal: texto à esquerda + mockup de navegador à direita, ou mockup centralizado com título acima.

## 8. Preview e render

```bash
cd video && npx remotion studio            # preview; abra a URL no browser embutido
npx remotion still PromoLandscape out/frame.png --frame=90   # checar um frame
npx remotion render PromoLandscape out/promo-16x9.mp4 --codec=h264 --crf=18 --pixel-format=yuv420p
npx remotion render PromoVertical  out/promo-9x16.mp4 --codec=h264 --crf=18 --pixel-format=yuv420p
```

- Para pós-produção pesada no FFmpeg, renderize um master sem perda: `--codec=prores --prores-profile=hq`
  (saída `.mov`), e gere os MP4 finais com `ffmpeg-post-production`.
- `--concurrency=50%` se a máquina travar. `--frames=0-89` para renderizar só um trecho.
- Sem áudio no master se a mixagem for feita no FFmpeg: `--muted`.

## 9. Checklist antes de dizer "pronto"

- [ ] `npx tsc --noEmit` limpo em `video/`.
- [ ] Studio abre as duas composições sem erro no console.
- [ ] Stills de 3–4 frames-chave conferidos visualmente (início de cada cena, CTA).
- [ ] Nenhuma animação CSS / `Math.random` / `Date` (grep).
- [ ] Render dos dois formatos concluído; duração confere com `TOTAL_FRAMES / FPS`.
- [ ] Nenhum dado pessoal real visível (use conta demo — ver `playwright-ui-capture`).
