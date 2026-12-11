---
name: motion-design-ui
description: Use ao definir ou revisar a direção de arte e o movimento do vídeo promocional (SaaS/web) do InvestTrack — proíbe animação linear, exige spring physics com leve overshoot, mockups de navegador/celular com perspectiva 3D suave, zoom-in em interações, cursor, kinetic typography, ritmo e paleta.
---

# Motion design para vídeo de produto (SaaS/web)

Regras de direção de arte. Implementação em Remotion: `remotion-video`. Estas regras valem para toda cena;
revise cada cena contra a checklist final antes de render.

## 1. Proibições

- **Movimento linear proibido.** Nada de `interpolate(frame, [a, b], [x, y])` sem `easing` para posição, escala ou rotação.
  Movimento vem de `spring()`. Easing linear só é aceito em: loops contínuos de fundo (gradiente girando lento) e progressão de número que precisa ser exata.
- Proibido CSS `transition`/`@keyframes` (não-determinístico no render).
- Proibido elemento que "aparece" no frame sem entrada (pop seco). Exceção: corte seco intencional sincronizado com batida.
- Proibido mais de 2 famílias tipográficas. Use **Inter** (fonte do site), variando peso (400/600/800).
- Proibido texto em tela por menos de ~1 s por 3 palavras (não dá para ler).
- Proibido easing "bounce" exagerado ou elástico com várias oscilações. Overshoot é **leve**: uma passada, 3–8 %.
- Proibido drop shadow preta dura, glow neon, gradiente arco-íris. O site é sóbrio (preto, cinza, azul `#1f6feb`).

## 2. Springs — presets

```ts
// video/src/lib/springs.ts
import type {SpringConfig} from 'remotion';

// Entrada padrão de UI: rápida, overshoot ~5 %
export const SPRING_SNAPPY: Partial<SpringConfig> = {damping: 14, stiffness: 180, mass: 0.9};
// Elementos grandes (mockup, card hero): mais peso, overshoot ~3 %
export const SPRING_HEAVY: Partial<SpringConfig> = {damping: 18, stiffness: 120, mass: 1.2};
// Texto / kinetic typography: vivo, overshoot ~6–8 %
export const SPRING_POP: Partial<SpringConfig> = {damping: 12, stiffness: 200, mass: 0.7};
// Câmera (zoom, pan): sem overshoot perceptível, assentamento suave
export const SPRING_CAMERA: Partial<SpringConfig> = {damping: 26, stiffness: 90, mass: 1};
// Saída / transição: sem overshoot
export const SPRING_EXIT: Partial<SpringConfig> = {damping: 200};
```

Como saber se o overshoot está certo: gere stills nos frames 6, 10, 14 após a entrada; a escala deve passar de 1
uma vez (até ~1.05) e voltar. Se oscila 2+ vezes, aumente `damping`.

Entradas: escala 0.92→1 + translateY 40→0 px + opacidade 0→1 (opacidade com `Easing.out(Easing.cubic)` em ~8 frames).
Saídas: mais rápidas que entradas (≈ 60 % da duração), sem overshoot, para cima ou com fade.

## 3. Coreografia e ritmo

- **Stagger:** elementos irmãos entram com 3–5 frames de atraso entre si (`delay: i * 4`). Nunca todos juntos.
- Hierarquia: título → mockup → detalhes/badges. O olho segue a ordem de entrada.
- **Movimento contínuo:** nenhum frame pode ser 100 % estático por mais de ~1 s. Mockup parado ganha "drift"
  (escala 1→1.03 ao longo da cena, `SPRING_CAMERA` lento ou `Easing.inOut(Easing.sin)`).
- Cortes na batida da trilha (ver `ffmpeg-post-production` para BPM). A 120 BPM, batida = 15 frames @30 fps.
- Transições entre cenas: 10–14 frames, `slide`/`wipe` com spring de saída, ou corte seco na batida forte.

## 4. Mockup de navegador com perspectiva 3D

Janela escura minimalista: barra com 3 bolinhas, URL `investtrack.online`, cantos 16 px, borda 1 px `#262626`,
sombra suave e longa.

```tsx
// rotação de repouso leve; entra mais inclinado e "assenta" com spring
const enter = spring({frame, fps, config: SPRING_HEAVY});
const rotX = interpolate(enter, [0, 1], [18, 6]);     // graus
const rotY = interpolate(enter, [0, 1], [-22, -10]);
const drift = interpolate(frame, [0, durationInFrames], [0, 3], {easing: Easing.inOut(Easing.sin)});

<div style={{perspective: 2400, perspectiveOrigin: '50% 40%'}}>
  <div style={{
    transform: `rotateX(${rotX}deg) rotateY(${rotY + drift}deg) scale(${0.85 + 0.15 * enter})`,
    transformStyle: 'preserve-3d', borderRadius: 16, overflow: 'hidden',
    border: '1px solid #262626',
    boxShadow: '0 60px 120px -30px rgba(0,0,0,.7), 0 0 0 1px rgba(255,255,255,.04)',
  }}>
    {/* barra + <Img src={staticFile('captures/landscape/carteira@2x.png')} /> */}
  </div>
</div>
```

Limites: `rotateX` ≤ 12°, `rotateY` ≤ 15° em repouso. Mais que isso distorce o texto e ninguém lê.
Na cena em que a feature precisa ser lida, termine **de frente** (rot 0) ou quase.

Vertical (9:16): mockup de celular (cantos 48 px, moldura 10 px `#161616`), mesmas regras, rotação menor (≤ 8°).

Fundo: preto `#000` com um gradiente radial azul bem sutil (`#1f6feb` a 8–12 % de opacidade) atrás do mockup,
e opcionalmente grade fina ou ruído a 3 %. Nada que dispute com a UI.

## 5. Zoom-in em interações (câmera)

Toda interação relevante (clique, digitação, número mudando) ganha zoom de câmera no ponto de ação.

```tsx
// ZoomFocus: escala o conteúdo em torno do ponto (x, y) em px da captura
const z = spring({frame: frame - zoomAt, fps, config: SPRING_CAMERA});
const zOut = spring({frame: frame - zoomOutAt, fps, config: SPRING_CAMERA});
const scale = 1 + (targetScale - 1) * (z - zOut);   // targetScale 1.6–2.2
<div style={{transform: `scale(${scale})`, transformOrigin: `${x}px ${y}px`}}>{children}</div>
```

- Comece o zoom **6–10 frames antes** do clique; o clique acontece com a câmera quase parada.
- Zoom máximo 2.2x com screenshot @2x (acima disso fica borrado).
- Clique: cursor encolhe para 0.85 por 3 frames + anel `#1f6feb` expandindo (raio 0→40 px, opacidade 0.6→0) + SFX de clique no mesmo frame.
- Use os tempos de `clicks.json` gerado pelo `playwright-ui-capture`.
- Pode combinar zoom com leve desfoque do resto (máscara radial) para foco, sem exagero.

## 6. Cursor

- Cursor próprio (SVG branco com contorno preto, sombra leve), tamanho 32–40 px em 1080p.
- Trajetória curva (Bézier com ponto de controle deslocado), nunca reta, com spring ao chegar (`SPRING_SNAPPY`).
- Desacelera antes do alvo; pausa 4–6 frames antes de clicar.
- Some quando não há interação (fade 6 frames). Cursor parado no meio da tela é ruído.

## 7. Kinetic typography

- Frases curtas: 2–6 palavras por tela. Benefício, não feature ("Seu IR pronto em minutos", não "Módulo de DARF").
- Entrada **palavra a palavra** (stagger 3–4 frames) com `SPRING_POP`: translateY 30→0 + escala 0.9→1 + opacidade.
  Ou **máscara de revelação**: palavra sobe de trás de um `overflow: hidden`.
- Palavra-chave em destaque: cor `#1f6feb` ou `#3fb950` (ganho), ou peso 800, e um sublinhado que "desenha"
  (`scaleX` 0→1 com spring, `transformOrigin: left`).
- Números (rentabilidade, patrimônio): contagem animada com `Easing.out(Easing.expo)` em 20–30 frames,
  `font-variant-numeric: tabular-nums` para não tremer, formato pt-BR (`R$ 12.345,67`, `+18,4%`).
- Tamanhos 1080p: título 72–96 px / 800, apoio 36–44 px / 500. Vertical: título 84–110 px.
- `letterSpacing: -0.02em` em títulos grandes. Contraste mínimo 4.5:1.

## 8. Cor e luz

| Uso | Cor |
|---|---|
| Fundo | `#000000` / `#0a0a0a` |
| Texto | `#ededed`, secundário `#8f8f8f` |
| Acento / marca / foco | `#1f6feb` |
| Ganho | `#3fb950` |
| Perda | `#f85149` (usar pouco num promo) |

Fonte da verdade: `web/src/styles/tokens.css` (bloco dark).

## 9. Checklist por cena

- [ ] Nenhum movimento linear; toda entrada usa spring com overshoot leve (1 passada).
- [ ] Stagger entre elementos irmãos.
- [ ] Algo se move em todo segundo de tela.
- [ ] Interação mostrada com zoom + cursor + SFX sincronizados.
- [ ] Mockup ≤ 12°/15° de rotação e legível no momento-chave.
- [ ] Texto legível pelo tempo mínimo, dentro da safe area (vertical: 250 px topo/base).
- [ ] Só Inter, só cores do tema.
