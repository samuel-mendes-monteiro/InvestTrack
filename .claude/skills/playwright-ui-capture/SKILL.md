---
name: playwright-ui-capture
description: Use ao gravar ou capturar telas do site InvestTrack com Playwright para o vídeo promocional — vídeo ou screenshots em alta resolução (1920x1080 e 1080x1920), smooth scrolling com easing, cursor customizado, espera de fontes/animações/rede antes de gravar, conta demo sem dados reais.
---

# Playwright — captura de UI para o promo

Objetivo: gerar material limpo e determinístico de `web/` para `video/public/captures/`, consumido pelo Remotion
(`remotion-video`). Direção de arte em `motion-design-ui`; quais telas gravar em `promo-storyboard`.

## 1. Setup

Scripts de captura vivem em `video/capture/` (TypeScript, rodados com `npx tsx`). Não use `web/` para isso.

```bash
cd video
npm i -D playwright tsx
npx playwright install chromium
```

Alvo: dev server local com dados demo (`.claude/launch.json` → config `web-demo`, porta 5174, API em 8010),
nunca a conta real em produção. Suba com `preview_start {name: "web-demo"}` ou deixe o usuário subir.

**Dados:** só conta/portfólio demo. Credenciais via env (`DEMO_EMAIL`, `DEMO_PASSWORD`) ou seed do projeto,
nunca no código. Faça login uma vez e salve `storageState` (`capture/.auth/demo.json`, no `.gitignore`).

## 2. Duas estratégias — escolha por cena

| Estratégia | Quando | Qualidade |
|---|---|---|
| **A. Screenshots PNG** (`deviceScaleFactor: 2`) animados no Remotion | Telas estáticas, zoom, parallax, mockup 3D. **Padrão.** | Máxima (nítido em qualquer zoom) |
| **B. Vídeo de interação** (CDP screencast → frames → FFmpeg) | Digitação, dropdown abrindo, gráfico animando | Alta, se via screencast |
| C. `recordVideo` nativo | Só rascunho/referência | Baixa (VP8 ~1 Mbps, artefatos) |

Regra: se a cena pode ser feita com screenshot + animação no Remotion, faça assim. Zoom em vídeo gravado em
1x fica borrado; screenshot @2x aguenta zoom de 2x.

## 3. Contextos de alta resolução

```ts
// capture/contexts.ts
import {chromium, devices, type BrowserContextOptions} from 'playwright';

export const LANDSCAPE: BrowserContextOptions = {
  viewport: {width: 1920, height: 1080},
  deviceScaleFactor: 2,          // screenshots 3840x2160 → zoom sem perda
  colorScheme: 'dark',           // tokens.css usa prefers-color-scheme
  reducedMotion: 'no-preference',
  locale: 'pt-BR', timezoneId: 'America/Sao_Paulo',
};

// 1080x1920 = viewport lógico de celular 360x640 @3x
export const VERTICAL: BrowserContextOptions = {
  ...devices['Pixel 7'],
  viewport: {width: 360, height: 640},
  deviceScaleFactor: 3,
  isMobile: true, hasTouch: true,
  colorScheme: 'dark', locale: 'pt-BR', timezoneId: 'America/Sao_Paulo',
};

export const launch = () => chromium.launch({headless: true, args: ['--force-color-profile=srgb', '--hide-scrollbars']});
```

- Para 1080x1920 "desktop esticado" (layout desktop em pé) use `viewport: {width: 1080, height: 1920}, deviceScaleFactor: 1`,
  mas o layout mobile real (360@3x) costuma ficar melhor.
- Fixe data/hora se a UI mostrar "hoje": `await page.clock.setFixedTime(new Date('2026-12-10T10:00:00-03:00'))`.

## 4. Esperar a página estar pronta (sempre antes de capturar)

```ts
// capture/ready.ts
import type {Page} from 'playwright';

export async function waitForReady(page: Page) {
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready);                     // Inter carregada
  await page.waitForFunction(() =>
    [...document.images].every((img) => img.complete && img.naturalWidth > 0));
  // animações CSS/WAAPI finitas terminadas (ignora infinitas: spinners)
  await page.evaluate(() => Promise.all(
    document.getAnimations()
      .filter((a) => a.effect?.getTiming().iterations !== Infinity)
      .map((a) => a.finished.catch(() => {}))));
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"], .skeleton'));
  await page.waitForTimeout(300);                                       // folga p/ Recharts assentar
}
```

Também esconda ruído antes de gravar:

```ts
await page.addStyleTag({content: `
  ::-webkit-scrollbar { display: none !important; }
  * { scrollbar-width: none !important; caret-color: transparent !important; }
  [data-toast], .cookie-banner { display: none !important; }
`});
```

## 5. Cursor customizado (só para estratégia B)

Headless não desenha cursor. Injete um cursor limpo e esconda o nativo. Na estratégia A o cursor é
um componente do Remotion (`motion-design-ui`), não da página.

```ts
// capture/cursor.ts
export const CURSOR_SCRIPT = `
(() => {
  const c = document.createElement('div');
  c.id = '__promo_cursor';
  c.innerHTML = '<svg width="28" height="28" viewBox="0 0 28 28"><path d="M5 3l17 9-7.5 2L11 22z" fill="#fff" stroke="#000" stroke-width="1.5" stroke-linejoin="round"/></svg>';
  Object.assign(c.style, {position:'fixed', left:'0', top:'0', zIndex:'2147483647', pointerEvents:'none',
    transform:'translate(-100px,-100px)', filter:'drop-shadow(0 2px 4px rgba(0,0,0,.4))', transition:'none'});
  const style = document.createElement('style');
  style.textContent = '*{cursor:none!important}';
  document.addEventListener('DOMContentLoaded', () => { document.body.appendChild(c); document.head.appendChild(style); });
  addEventListener('mousemove', (e) => { c.style.transform = 'translate(' + (e.clientX-4) + 'px,' + (e.clientY-3) + 'px)'; }, true);
  addEventListener('mousedown', () => { c.style.scale = '0.85'; }, true);
  addEventListener('mouseup',   () => { c.style.scale = '1'; }, true);
})();`;
// uso: await context.addInitScript(CURSOR_SCRIPT);
```

Movimento humano (nunca teleporte): caminho com easing em muitos passos.

```ts
export async function moveTo(page: Page, x: number, y: number, ms = 700) {
  const from = await page.evaluate(() => (window as any).__lastMouse ?? {x: 960, y: 540});
  const steps = Math.round(ms / 16);
  for (let i = 1; i <= steps; i++) {
    const t = i / steps, e = t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t + 2, 3) / 2;   // easeInOutCubic
    await page.mouse.move(from.x + (x - from.x) * e, from.y + (y - from.y) * e);
    await page.waitForTimeout(16);
  }
  await page.evaluate(([x, y]) => ((window as any).__lastMouse = {x, y}), [x, y]);
}

export async function clickEl(page: Page, selector: string) {
  const box = (await page.locator(selector).boundingBox())!;
  await moveTo(page, box.x + box.width / 2, box.y + box.height / 2);
  await page.waitForTimeout(150);
  await page.mouse.down(); await page.waitForTimeout(90); await page.mouse.up();
}
```

Registre o timestamp de cada clique (ms desde o início) num JSON: vira o tempo dos SFX de clique e do zoom-in.

## 6. Smooth scrolling

`page.mouse.wheel` gera saltos. Role com rAF + easing dentro da página:

```ts
export async function smoothScrollTo(page: Page, y: number, ms = 1600) {
  await page.evaluate(([target, dur]) => new Promise<void>((done) => {
    const start = scrollY, dist = target - start, t0 = performance.now();
    const ease = (t: number) => 1 - Math.pow(1 - t, 4);                 // easeOutQuart
    const step = (now: number) => {
      const t = Math.min(1, (now - t0) / dur);
      scrollTo(0, start + dist * ease(t));
      t < 1 ? requestAnimationFrame(step) : done();
    };
    requestAnimationFrame(step);
  }), [y, ms] as const);
}
// para um elemento: const y = await page.locator(sel).evaluate(el => el.getBoundingClientRect().top + scrollY - 120);
```

Desative `scroll-behavior: smooth` do site antes (`html{scroll-behavior:auto!important}`) para não somar dois easings.
Alternativa na estratégia A: screenshot de página inteira (`fullPage: true`) e o scroll é feito no Remotion com spring — mais controle.

## 7. Estratégia A — screenshots

```ts
await page.goto(`${BASE}/carteira`); await waitForReady(page);
await page.screenshot({path: `${OUT}/carteira@2x.png`, animations: 'disabled', caret: 'hide'});
await page.locator('[data-testid="chart"]').screenshot({path: `${OUT}/chart@2x.png`, omitBackground: true});
await page.screenshot({path: `${OUT}/landing-full@2x.png`, fullPage: true});
```

## 8. Estratégia B — vídeo de alta qualidade via CDP screencast

```ts
const cdp = await context.newCDPSession(page);
let i = 0; const t0 = Date.now(); const stamps: number[] = [];
cdp.on('Page.screencastFrame', async ({data, sessionId, metadata}) => {
  await fs.writeFile(`${OUT}/frames/${String(i++).padStart(5, '0')}.jpg`, Buffer.from(data, 'base64'));
  stamps.push(metadata.timestamp!);
  await cdp.send('Page.screencastFrameAck', {sessionId});
});
await cdp.send('Page.startScreencast', {format: 'jpeg', quality: 95, maxWidth: 3840, maxHeight: 2160, everyNthFrame: 1});
// ... interações (clickEl, smoothScrollTo, page.keyboard.type(txt, {delay: 70}))
await cdp.send('Page.stopScreencast');
```

Screencast emite frames só quando a tela muda (taxa variável). Monte com timestamps reais
(ver `ffmpeg-post-production` → "frames com taxa variável") ou, mais simples, duplique para 30 fps constante.

`recordVideo` nativo (rascunho): `newContext({...LANDSCAPE, deviceScaleFactor: 1, recordVideo: {dir, size: {width: 1920, height: 1080}}})`;
o arquivo só existe após `context.close()`; converta o `.webm` com FFmpeg.

## 9. Saídas e nomes

```
video/public/captures/
  landscape/<cena>@2x.png | <cena>.mp4
  vertical/<cena>@3x.png  | <cena>.mp4
  clicks.json              # [{scene, ms, x, y}] para SFX e zoom
```

## 10. Checklist

- [ ] Dev server demo rodando; nenhuma request para produção (`page.on('request')` e falhe se o host não for localhost).
- [ ] Nenhum dado pessoal, e-mail real ou valor de carteira real visível.
- [ ] `waitForReady` antes de toda captura; sem skeleton, spinner, toast, scrollbar.
- [ ] Fonte Inter visível (compare com o site, não fallback).
- [ ] Resolução conferida: `ffprobe`/`file` mostra 3840x2160 (A) ou 1920x1080+ (B).
- [ ] Conferir 1–2 PNGs visualmente (Read na imagem) antes de passar ao Remotion.
