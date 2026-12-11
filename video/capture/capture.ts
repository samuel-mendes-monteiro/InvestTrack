// Captures every screen of video/STORYBOARD.md from the local promo account.
//
//   PROMO_URL=http://localhost:5175 npx tsx capture/capture.ts [png|rentabilidade|importar|all] [landscape|vertical]
//
// Needs the promo API (port 8011) and the web-promo dev server running; see
// the "Dados demo" section of STORYBOARD.md.
import {mkdir, writeFile, readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import type {Page} from 'playwright';
import {
  BASE, FORMATS, type Click, type Format, CURSOR_SCRIPT, clickAt, launch, moveTo, newContext,
  placeMouse, startScreencast, waitForReady,
} from './lib.ts';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const OUT = `${ROOT}public/captures`;
const FRAMES = `${ROOT}capture/.frames`;
const STATEMENT = `${ROOT}seed/extrato-b3-demo.xlsx`;

const [what = 'all', only] = process.argv.slice(2);
const formats: Format[] = only ? [only as Format] : ['landscape', 'vertical'];

async function shot(page: Page, name: string, format: Format, opts: {fullPage?: boolean} = {}) {
  const path = `${OUT}/${format}/${name}${FORMATS[format].suffix}.png`;
  await page.screenshot({path, animations: 'disabled', caret: 'hide', ...opts});
  console.log(`  ${path.replace(ROOT, 'video/')}`);
}

async function element(page: Page, selector: string, name: string, format: Format) {
  const path = `${OUT}/${format}/${name}${FORMATS[format].suffix}.png`;
  const el = page.locator(selector).first();
  await el.scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await el.screenshot({path, animations: 'disabled', caret: 'hide'});
  console.log(`  ${path.replace(ROOT, 'video/')}`);
}

async function open(page: Page, path: string) {
  await page.goto(`${BASE}${path}`);
  await waitForReady(page);
}

/** Strategy A: still screenshots, animated later in Remotion. */
async function pngs(format: Format) {
  const browser = await launch(format);
  const {page} = await newContext(browser, format);
  console.log(`PNG ${format}`);

  await open(page, '/');
  await shot(page, 'carteira', format);
  await shot(page, 'carteira-full', format, {fullPage: true});
  await element(page, 'section:has(#wallets-title)', 'carteiras', format);

  await open(page, '/rentabilidade?periodo=1Y');
  await shot(page, 'rentabilidade', format);
  await element(page, 'section:has(h2:text-is("Rentabilidade acumulada"))', 'rentabilidade-card', format);

  await open(page, '/proventos');
  await shot(page, 'proventos', format);
  await shot(page, 'proventos-full', format, {fullPage: true});

  await open(page, '/imposto');
  await shot(page, 'imposto', format);
  await element(page, 'table[aria-label="Imposto por mês"] tr:has-text("Nov")', 'darf', format);

  await open(page, '/patrimonio');
  await shot(page, 'patrimonio', format);

  await browser.close();
}

// Physical pixels (viewport x deviceScaleFactor): 4K keeps zoom-ins sharp.
/** Where the key elements are on each screenshot, in CSS pixels of the page
 * (multiply by the suffix scale for image pixels). Remotion aims its zooms
 * and scrolls with these, so they never drift when the UI changes. */
const ANCHORS: Record<string, Record<string, string>> = {
  '/': {
    positions: 'table[aria-label="Posições"]',
    itsa4: 'table[aria-label="Posições"] tbody tr:has-text("ITSA4")',
    wallets: 'section:has(#wallets-title)',
    patrimonio: 'main :text-is("Patrimônio")',
  },
  '/rentabilidade?periodo=1Y': {
    card: 'section:has(h2:text-is("Rentabilidade acumulada"))',
    total: 'section:has(h2:text-is("Rentabilidade acumulada")) :text-matches("^[+-][0-9]+,[0-9]+%$")',
  },
  '/proventos': {
    receber: 'h2:text-is("A receber")',
    firstRow: 'table >> nth=0 >> tbody tr >> nth=0',
  },
  '/imposto': {
    table: 'table[aria-label="Imposto por mês"]',
    nov: 'table[aria-label="Imposto por mês"] tr:has-text("Nov")',
    darfCell: 'table[aria-label="Imposto por mês"] tr:has-text("Nov") > :nth-child(5)',
  },
  '/patrimonio': {
    gain: 'main :text-matches("^[+]R[$] [0-9.]+,[0-9]{2}$")',
  },
};

async function layout(format: Format) {
  const browser = await launch(format);
  const {page} = await newContext(browser, format);
  const result: Record<string, Record<string, {x: number; y: number; width: number; height: number; text: string} | null>> = {};
  for (const [path, anchors] of Object.entries(ANCHORS)) {
    await open(page, path);
    result[path] = {};
    for (const [name, selector] of Object.entries(anchors)) {
      const box = await page.locator(selector).first().evaluate((el) => {
        const r = el.getBoundingClientRect();
        return {x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height, text: (el as HTMLElement).innerText.slice(0, 80)};
      }).catch(() => null);
      result[path][name] = box;
      if (!box) console.log(`  missing ${path} ${name}`);
    }
  }
  await writeFile(`${OUT}/${format}/layout.json`, JSON.stringify(result, null, 2) + '\n');
  console.log(`  public/captures/${format}/layout.json`);
  await browser.close();
}

const SIZE ={landscape: {width: 3840, height: 2160}, vertical: {width: 1080, height: 1920}};

/** Strategy B: screencast of the period switch on the return chart. */
async function castRentabilidade(format: Format, clicks: Click[]) {
  const browser = await launch(format);
  const {context, page} = await newContext(browser, format);
  await context.addInitScript(CURSOR_SCRIPT);
  await open(page, '/rentabilidade?periodo=ALL');
  await page.reload(); // the cursor script runs on load
  await waitForReady(page);
  // The cursor stays in the header: crossing the chart would open its tooltip.
  const vp = page.viewportSize()!;
  placeMouse(vp.width * 0.55, vp.height * 0.03);
  await page.mouse.move(vp.width * 0.55, vp.height * 0.03);

  const stop = await startScreencast(context, page, `${FRAMES}/${format}-rentabilidade`, SIZE[format]);
  const t0 = Date.now();
  await page.waitForTimeout(600);
  clicks.push(await clickAt(page, page.getByRole('button', {name: '1A', exact: true}).or(page.getByRole('radio', {name: '1A'})).first(), 'rentabilidade', t0));
  await waitForReady(page);
  await page.waitForTimeout(1500); // chart redraw on camera
  await moveTo(page, vp.width * 0.6, vp.height * 0.03, 600);
  await page.waitForTimeout(500);
  console.log(`  ${await stop()} frames → capture/.frames/${format}-rentabilidade`);
  await browser.close();
}

/** Strategy B: screencast of the B3 statement import, then undo it. */
async function castImportar(format: Format, clicks: Click[]) {
  const browser = await launch(format);
  const {context, page} = await newContext(browser, format);
  await context.addInitScript(CURSOR_SCRIPT);
  await open(page, '/operacoes');
  await page.reload();
  await waitForReady(page);
  const vp = page.viewportSize()!;
  placeMouse(vp.width * 0.5, vp.height * 0.6);
  await page.mouse.move(vp.width * 0.5, vp.height * 0.6);

  // The file input's own button and "No file chosen" come from the browser in
  // English (headless Chromium on macOS ignores --lang): hide them, and show
  // only the file name once it is picked.
  await page.addStyleTag({content: `
    input[type=file]::file-selector-button { display: none; }
    input[type=file]:not(.picked) { color: transparent; }`});
  const stop = await startScreencast(context, page, `${FRAMES}/${format}-importar`, SIZE[format]);
  const t0 = Date.now();
  await page.waitForTimeout(500);
  clicks.push(await clickAt(page, page.getByRole('button', {name: 'Importar extrato da B3'}), 'importar-abrir', t0));
  await page.waitForTimeout(700);
  // A native file picker can't be filmed: the cursor clicks the field and the
  // file is handed to the input, as if picked.
  const input = page.locator('input[type="file"]');
  clicks.push(await clickAt(page, input, 'importar-arquivo', t0));
  await input.setInputFiles(STATEMENT);
  await input.evaluate((el) => el.classList.add('picked'));
  const confirm = page.getByRole('button', {name: /^Importar \d+ operaç/});
  await confirm.waitFor();
  await page.waitForTimeout(1200); // preview on camera
  clicks.push(await clickAt(page, confirm, 'importar-confirmar', t0));
  await page.getByRole('status').filter({hasText: /importada/}).waitFor();
  await page.waitForTimeout(1500);
  console.log(`  ${await stop()} frames → capture/.frames/${format}-importar`);

  // Undo: delete what the statement added (December 2026), so the account is
  // back to the seed and the next take imports the same 3 trades.
  const ops: {id: number; date: string}[] = await (await page.request.get(`${BASE}/api/operations`)).json();
  for (const op of ops.filter((o) => o.date >= '2026-12-01')) {
    const r = await page.request.delete(`${BASE}/api/operations/${op.id}`);
    if (!r.ok()) throw new Error(`could not undo operation ${op.id}: HTTP ${r.status()}`);
  }
  await browser.close();
}

async function main() {
  for (const f of formats) await mkdir(`${OUT}/${f}`, {recursive: true});
  const clicksPath = `${OUT}/clicks.json`;
  const clicks: Record<string, Click[]> = JSON.parse(await readFile(clicksPath, 'utf8').catch(() => '{}'));

  for (const format of formats) {
    if (what === 'png' || what === 'all') await pngs(format);
    if (what === 'layout' || what === 'png' || what === 'all') await layout(format);
    if (what === 'rentabilidade' || what === 'all') {
      clicks[`${format}-rentabilidade`] = [];
      await castRentabilidade(format, clicks[`${format}-rentabilidade`]);
    }
    if (what === 'importar' || what === 'all') {
      clicks[`${format}-importar`] = [];
      await castImportar(format, clicks[`${format}-importar`]);
    }
  }
  await writeFile(clicksPath, JSON.stringify(clicks, null, 2) + '\n');
  console.log(`clicks → public/captures/clicks.json`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
