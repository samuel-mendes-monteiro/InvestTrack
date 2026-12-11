// Shared helpers for the promo captures: browser contexts, readiness, cursor,
// screencast recording. See .claude/skills/playwright-ui-capture/SKILL.md.
import {chromium, devices, type Browser, type BrowserContext, type BrowserContextOptions, type Page} from 'playwright';
import {mkdir, rm, writeFile} from 'node:fs/promises';

export const BASE = process.env.PROMO_URL ?? 'http://localhost:5175';
// Test account created by video/seed/promo_seed.py (local database only).
const EMAIL = process.env.PROMO_EMAIL ?? 'promo@investtrack.local';
const PASSWORD = process.env.PROMO_PASSWORD ?? 'promo-password';

const COMMON: BrowserContextOptions = {
  colorScheme: 'dark', // tokens.css follows prefers-color-scheme
  locale: 'pt-BR',
  timezoneId: 'America/Sao_Paulo',
};

export const FORMATS = {
  // 3840x2160 screenshots: Remotion can zoom 2x without blur
  landscape: {...COMMON, viewport: {width: 1920, height: 1080}, deviceScaleFactor: 2, suffix: '@2x'},
  // 1080x1920 = a 360x640 phone at 3x, with the app's real mobile layout
  vertical: {
    ...COMMON, ...devices['Pixel 7'], ...COMMON,
    viewport: {width: 360, height: 640}, deviceScaleFactor: 3, isMobile: true, hasTouch: true, suffix: '@3x',
  },
} as const;
export type Format = keyof typeof FORMATS;

// Without --force-device-scale-factor the CDP screencast sends frames at CSS
// size (1920x1080, 360x640) whatever the context's deviceScaleFactor.
export const launch = (format: Format) =>
  chromium.launch({
    headless: true,
    args: ['--lang=pt-BR', '--force-color-profile=srgb', '--hide-scrollbars', `--force-device-scale-factor=${FORMATS[format].deviceScaleFactor}`],
  });

/** A logged-in context. Every request must stay on this machine: the promo
 * never touches production or real accounts. */
export async function newContext(browser: Browser, format: Format, extra: BrowserContextOptions = {}) {
  const {suffix: _, ...options} = FORMATS[format];
  const context = await browser.newContext({...options, ...extra});
  await context.route('**/*', (route) => {
    const host = new URL(route.request().url()).hostname;
    return host === 'localhost' || host === '127.0.0.1' ? route.continue() : route.abort();
  });
  await context.addInitScript(HIDE_NOISE);
  const page = await context.newPage();
  await page.goto(`${BASE}/entrar`);
  await page.getByLabel('E-mail').fill(EMAIL);
  await page.getByLabel('Senha').fill(PASSWORD);
  await page.getByRole('button', {name: 'Entrar'}).click();
  await page.waitForURL(`${BASE}/`);
  return {context, page};
}

const HIDE_NOISE = `
document.addEventListener('DOMContentLoaded', () => {
  const s = document.createElement('style');
  s.textContent = '::-webkit-scrollbar{display:none!important}*{scrollbar-width:none!important;caret-color:transparent!important}html{scroll-behavior:auto!important}';
  document.head.appendChild(s);
});`;

/** Wait until nothing on the page is still loading or moving. */
export async function waitForReady(page: Page) {
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready);
  // The app shows these while it downloads price history or computes.
  await page.waitForFunction(
    () => !/Baixando o histórico|Calculando…|Carregando|Atualizando a renda fixa|Aguardando o histórico/.test(document.body.innerText),
    undefined,
    {timeout: 180_000, polling: 1000},
  );
  await page.waitForLoadState('networkidle');
  await page.evaluate(() =>
    Promise.all(
      document.getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => {})),
    ),
  );
  await page.waitForTimeout(800); // Recharts finishes its own animation
}

// --- cursor (screencasts only; PNG scenes get Remotion's cursor) ------------

export const CURSOR_SCRIPT = `
(() => {
  const add = () => {
    const c = document.createElement('div');
    c.id = '__promo_cursor';
    c.innerHTML = '<svg width="30" height="30" viewBox="0 0 28 28"><path d="M5 3l17 9-7.5 2L11 22z" fill="#fff" stroke="#000" stroke-width="1.5" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, {position:'fixed', left:'0', top:'0', zIndex:'2147483647', pointerEvents:'none',
      transform:'translate(-100px,-100px)', filter:'drop-shadow(0 2px 4px rgba(0,0,0,.45))', transition:'scale 80ms'});
    document.body.appendChild(c);
    const s = document.createElement('style');
    s.textContent = '*{cursor:none!important}';
    document.head.appendChild(s);
    addEventListener('mousemove', (e) => { c.style.transform = 'translate(' + (e.clientX-4) + 'px,' + (e.clientY-3) + 'px)'; }, true);
    addEventListener('mousedown', () => { c.style.scale = '0.85'; }, true);
    addEventListener('mouseup', () => { c.style.scale = '1'; }, true);
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', add) : add();
})();`;

let mouse = {x: 960, y: 540};

/** Move like a hand: eased, many small steps, never a jump. */
export async function moveTo(page: Page, x: number, y: number, ms = 700) {
  const from = {...mouse};
  const steps = Math.max(1, Math.round(ms / 16));
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; // easeInOutCubic
    await page.mouse.move(from.x + (x - from.x) * e, from.y + (y - from.y) * e);
    await page.waitForTimeout(16);
  }
  mouse = {x, y};
}

export function placeMouse(x: number, y: number) {
  mouse = {x, y};
}

export type Click = {scene: string; ms: number; x: number; y: number};

/** Move to the element's center and click; returns where and when. */
export async function clickAt(page: Page, locator: ReturnType<Page['locator']>, scene: string, t0: number): Promise<Click> {
  await locator.scrollIntoViewIfNeeded(); // on a phone the button may be below the fold
  await page.waitForTimeout(250);
  const box = (await locator.boundingBox())!;
  const x = box.x + box.width / 2, y = box.y + box.height / 2;
  await moveTo(page, x, y);
  await page.waitForTimeout(180);
  const ms = Date.now() - t0;
  await page.mouse.down();
  await page.waitForTimeout(90);
  await page.mouse.up();
  return {scene, ms, x, y};
}

// --- screencast --------------------------------------------------------------

/** Records JPEG frames with their timestamps; ffmpeg later turns them into a
 * constant 30 fps video (see video/capture/encode.sh). */
export async function startScreencast(context: BrowserContext, page: Page, dir: string, size: {width: number; height: number}) {
  await rm(dir, {recursive: true, force: true});
  await mkdir(dir, {recursive: true});
  const cdp = await context.newCDPSession(page);
  const frames: {file: string; t: number}[] = [];
  let i = 0;
  cdp.on('Page.screencastFrame', async ({data, sessionId, metadata}) => {
    const file = `${String(i++).padStart(5, '0')}.jpg`;
    frames.push({file, t: metadata.timestamp ?? Date.now() / 1000});
    await writeFile(`${dir}/${file}`, Buffer.from(data, 'base64'));
    await cdp.send('Page.screencastFrameAck', {sessionId}).catch(() => {});
  });
  await cdp.send('Page.startScreencast', {format: 'jpeg', quality: 92, maxWidth: size.width, maxHeight: size.height, everyNthFrame: 1});
  return async () => {
    await page.waitForTimeout(300);
    await cdp.send('Page.stopScreencast');
    await page.waitForTimeout(300);
    // ffmpeg concat list: each frame lasts until the next one
    const lines = frames.flatMap((f, k) => {
      const next = frames[k + 1]?.t ?? f.t + 0.5;
      return [`file '${f.file}'`, `duration ${(next - f.t).toFixed(4)}`];
    });
    lines.push(`file '${frames.at(-1)!.file}'`);
    await writeFile(`${dir}/list.txt`, lines.join('\n') + '\n');
    return frames.length;
  };
}
