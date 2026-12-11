// Original soundtrack + sound effects for the promo, synthesized here so there
// is no license to clear. 120 BPM in A minor (i–VI–III–VII), cut to the scene
// times in src/lib/timing.ts and the clicks recorded by the capture script.
//
//   npx tsx scripts/audio.ts      → out/audio/promo-{landscape,vertical}.wav
//
// The two formats differ only in the import clicks (their screencasts differ).
// Deterministic: the noise comes from a seeded PRNG.
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {FPS, scenesFor, totalFrames, type SceneId, type TimingFormat} from '../src/lib/timing.ts';

const SR = 48000;
const DUR = totalFrames('landscape') / FPS;
if (totalFrames('vertical') !== totalFrames('landscape')) throw new Error('formats must have the same length');
const N = Math.round(DUR * SR);
const BEAT = 0.5; // 120 BPM
const BAR = 4 * BEAT;

// ---------- timeline ----------

type Scene = SceneId;
/** Start (s) of each scene in the format being rendered; set by render(). */
let START = {} as Record<Scene, number>;
const timeline = (format: TimingFormat) =>
  Object.fromEntries(scenesFor(format).map((p) => [p.id, p.start / FPS])) as Record<Scene, number>;
const at = (scene: Scene, frame: number) => START[scene] + frame / FPS;

type Click = {scene: string; ms: number};
const CLICKS = JSON.parse(readFileSync(new URL('../public/captures/clicks.json', import.meta.url), 'utf8')) as Record<string, Click[]>;

/** Scene-time of each click in a screencast, mirroring the trims in scenes/Features.tsx. */
function screencastClicks(format: string, take: string, firstName: string, lead: number, rate: number) {
  const list = CLICKS[`${format}-${take}`];
  const first = Math.round((list.find((c) => c.scene === firstName)!.ms / 1000) * FPS);
  const trimBefore = Math.max(0, first - lead * rate);
  return list.map((c) => ((c.ms / 1000) * FPS - trimBefore) / rate).filter((f) => f >= 0);
}

// ---------- DSP helpers ----------

let seed = 0x1f6feb;
function rand() {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
const noise = () => rand() * 2 - 1;
const mtof = (m: number) => 440 * 2 ** ((m - 69) / 12);
const TAU = Math.PI * 2;

type Bus = {L: Float32Array; R: Float32Array};
const bus = (): Bus => ({L: new Float32Array(N), R: new Float32Array(N)});

/** Mono signal from a per-sample function of time. */
function gen(len: number, fn: (t: number, i: number) => number) {
  const out = new Float32Array(Math.round(len * SR));
  for (let i = 0; i < out.length; i++) out[i] = fn(i / SR, i);
  return out;
}

/** Mix a mono signal into a bus at time t; pan -1..1 (constant power), or a function of time. */
function place(b: Bus, t: number, sig: Float32Array, gain = 1, pan: number | ((t: number) => number) = 0) {
  const s0 = Math.round(t * SR);
  for (let i = 0; i < sig.length; i++) {
    const j = s0 + i;
    if (j < 0) continue;
    if (j >= N) break;
    const p = typeof pan === 'number' ? pan : pan(i / SR);
    const a = ((p + 1) * Math.PI) / 4;
    b.L[j] += sig[i] * gain * Math.cos(a);
    b.R[j] += sig[i] * gain * Math.sin(a);
  }
}

/** Chamberlin state-variable filter (2x oversampled, so it stays stable up to ~SR/3). */
class SVF {
  low = 0;
  band = 0;
  high = 0;
  constructor(private q = 0.7) {}
  run(x: number, fc: number) {
    const f = 2 * Math.sin((Math.PI * Math.min(fc, SR / 3)) / (2 * SR));
    for (let k = 0; k < 2; k++) {
      this.low += f * this.band;
      this.high = x - this.low - this.band / this.q;
      this.band += f * this.high;
    }
    return this;
  }
}

const env = (t: number, attack: number, tau: number) => (t < attack ? t / attack : Math.exp(-(t - attack) / tau));
/** Attack, hold at 1, then release over `rel` seconds ending at `len`. */
const ar = (t: number, len: number, attack: number, rel: number) =>
  Math.min(1, t / attack, Math.max(0, (len - t) / rel));

// ---------- instruments ----------

function kick() {
  let ph = 0;
  return gen(0.45, (t) => {
    ph += (TAU * (44 + 120 * Math.exp(-t / 0.028))) / SR;
    const body = Math.sin(ph) * env(t, 0.002, 0.26);
    return Math.tanh(1.6 * (body + noise() * Math.exp(-t / 0.003) * 0.25));
  });
}

function clap() {
  const f = new SVF(1.2);
  return gen(0.4, (t) => {
    const bursts = [0, 0.011, 0.022].reduce((a, d) => a + (t >= d ? Math.exp(-(t - d) / 0.006) : 0), 0);
    const e = bursts * 0.6 + Math.exp(-t / 0.11) * 0.5;
    return f.run(noise(), 1400).band * e;
  });
}

function hat(open = false) {
  const f = new SVF(0.8);
  return gen(open ? 0.35 : 0.08, (t) => f.run(noise(), 8000).high * env(t, 0.001, open ? 0.1 : 0.022));
}

function crash() {
  const f = new SVF(0.6);
  return gen(2.2, (t) => f.run(noise(), 5000).high * env(t, 0.002, 0.7));
}

function bassNote(m: number, len: number) {
  const f = new SVF(1.4);
  const hz = mtof(m);
  let ph = 0;
  return gen(len, (t) => {
    ph = (ph + hz / SR) % 1;
    const saw = 2 * ph - 1;
    const sub = Math.sin(TAU * ph);
    const fc = 160 + 1100 * Math.exp(-t / 0.07);
    return (f.run(saw, fc).low * 0.8 + sub * 0.7) * ar(t, len, 0.004, 0.04);
  });
}

/** Wide detuned-saw pad: returns [left, right]. */
function padChord(notes: number[], len: number, attack: number, release: number): [Float32Array, Float32Array] {
  const side = (detunes: number[]) => {
    const f = new SVF(0.9);
    const phases = notes.flatMap(() => detunes.map(() => rand()));
    return gen(len, (t) => {
      let s = 0;
      let k = 0;
      for (const m of notes)
        for (const c of detunes) {
          phases[k] = (phases[k] + (mtof(m) * 2 ** (c / 1200)) / SR) % 1;
          s += 2 * phases[k] - 1;
          k++;
        }
      const fc = 900 + 500 * Math.sin(TAU * 0.25 * t) + 600 * Math.min(1, t / 0.6);
      return (f.run(s, fc).low / (notes.length * detunes.length)) * ar(t, len, attack, release);
    });
  };
  return [side([-9, 4]), side([8, -3])];
}

function pluck(m: number, len = 0.35) {
  const hz = mtof(m);
  return gen(len, (t) => (Math.sin(TAU * hz * t) + 0.35 * Math.sin(TAU * 2 * hz * t) * Math.exp(-t / 0.05)) * env(t, 0.002, 0.11));
}

function bell(m: number) {
  const hz = mtof(m);
  const partials: [number, number, number][] = [
    [1, 1, 1.4],
    [2.76, 0.45, 0.6],
    [5.4, 0.22, 0.3],
    [8.93, 0.1, 0.15],
  ];
  return gen(2.2, (t) => partials.reduce((a, [r, g, d]) => a + g * Math.sin(TAU * hz * r * t) * env(t, 0.002, d), 0) * 0.5);
}

/** Filtered-noise swoosh; loudest at `peak` seconds into the sound. */
function whoosh(len: number, peak: number, lo = 350, hi = 4200) {
  const f = new SVF(1.6);
  return gen(len, (t) => {
    const rise = Math.min(1, t / peak);
    const fall = t > peak ? Math.exp(-(t - peak) / ((len - peak) / 3)) : 1;
    const fc = t < peak ? lo * (hi / lo) ** rise : hi * (lo / hi) ** Math.min(1, (t - peak) / (len - peak));
    return f.run(noise(), fc).band * rise ** 2 * fall;
  });
}

function riser(len: number) {
  const f = new SVF(2);
  let ph = 0;
  return gen(len, (t) => {
    const x = t / len;
    ph += (TAU * (180 + 700 * x * x)) / SR;
    return (f.run(noise(), 600 * (9000 / 600) ** x).band * 0.8 + Math.sin(ph) * 0.15) * x ** 2.2;
  });
}

function impact() {
  const k = kick();
  const lp = new SVF(0.7);
  let ph = 0;
  return gen(2.5, (t, i) => {
    ph += (TAU * (36 + 30 * Math.exp(-t / 0.08))) / SR;
    const boom = Math.sin(ph) * env(t, 0.003, 0.9);
    const dust = lp.run(noise(), 2500 * Math.exp(-t / 0.4) + 200).low * env(t, 0.002, 0.35);
    return (i < k.length ? k[i] * 0.7 : 0) + boom * 0.9 + dust * 0.5;
  });
}

function uiClick() {
  return gen(0.06, (t) =>
    Math.sin(TAU * 190 * t) * Math.exp(-t / 0.012) * 0.8 +
    Math.sin(TAU * 3200 * t) * Math.exp(-t / 0.004) * 0.5 +
    noise() * Math.exp(-t / 0.0015) * 0.4,
  );
}

function tick(hz = 2400) {
  return gen(0.05, (t) => Math.sin(TAU * hz * t) * Math.exp(-t / 0.01) + noise() * Math.exp(-t / 0.0015) * 0.2);
}

function blip(hz = 1320) {
  let ph = 0;
  return gen(0.15, (t) => {
    ph += (TAU * hz * (1 + 0.15 * Math.min(1, t / 0.03))) / SR;
    return Math.sin(ph) * env(t, 0.003, 0.05);
  });
}

function pop(hz = 420) {
  let ph = 0;
  return gen(0.14, (t) => {
    ph += (TAU * hz * (1 + 1.2 * Math.min(1, t / 0.05))) / SR;
    return Math.sin(ph) * env(t, 0.002, 0.045);
  });
}

// ---------- reverb (Freeverb-style) ----------

function reverb(send: Bus, wet = 1): Bus {
  const out = bus();
  const combs = [1116, 1188, 1277, 1356, 1422, 1491].map((n) => Math.round((n * SR) / 44100));
  const aps = [556, 441, 341].map((n) => Math.round((n * SR) / 44100));
  for (const [src, dst, spread] of [
    [send.L, out.L, 0],
    [send.R, out.R, 23],
  ] as const) {
    const cb = combs.map((n) => ({buf: new Float32Array(n + spread), i: 0, lp: 0}));
    const ab = aps.map((n) => ({buf: new Float32Array(n + spread), i: 0}));
    for (let j = 0; j < N; j++) {
      const x = src[j] * 0.015;
      let y = 0;
      for (const c of cb) {
        const o = c.buf[c.i];
        c.lp = o * 0.7 + c.lp * 0.3;
        c.buf[c.i] = x + c.lp * 0.84;
        c.i = (c.i + 1) % c.buf.length;
        y += o;
      }
      for (const a of ab) {
        const o = a.buf[a.i];
        a.buf[a.i] = y + o * 0.5;
        a.i = (a.i + 1) % a.buf.length;
        y = o - y;
      }
      dst[j] = y * wet;
    }
  }
  return out;
}

// ---------- arrangement ----------

// Am7 – Fmaj7 – C – G, one per bar; bass roots an octave and a half below.
const PROG = [
  {pad: [57, 60, 64, 67], root: 33},
  {pad: [53, 57, 60, 64], root: 29},
  {pad: [55, 60, 64, 67], root: 36},
  {pad: [55, 59, 62, 67], root: 31},
];
const chordAt = (t: number) => PROG[Math.floor(t / BAR) % PROG.length];

function render(format: TimingFormat) {
  seed = 0x1f6feb;
  START = timeline(format);
  const GROOVE_IN = START.carteira; // drums enter with the first feature
  const DROP = START.cta - BEAT; // drums stop half a beat before the CTA
  const CTA = START.cta;
  const drums = bus();
  const music = bus(); // pumped by the kick
  const sfx = bus();
  const send = bus(); // to the reverb

  const kicks: number[] = [];
  const K = kick();

  // Hook: hit on the first frame, sub swell, pad.
  place(drums, 0, impact(), 0.9);
  place(send, 0, impact(), 0.5);

  // Pad: one chord per bar until the CTA, then C add9 to the end.
  for (let t = 0; t < CTA; t += BAR) {
    const len = Math.min(BAR + 0.35, CTA - t + 0.4);
    const [l, r] = padChord(chordAt(t).pad, len, t === 0 ? 0.12 : 0.06, 0.35);
    place(music, t, l, 0.5, -0.8);
    place(music, t, r, 0.5, 0.8);
    place(send, t, l, 0.4, -0.5);
    place(send, t, r, 0.4, 0.5);
  }
  {
    const len = DUR - CTA;
    const [l, r] = padChord([60, 64, 67, 74], len, 0.05, 2.2);
    place(sfx, CTA, l, 0.6, -0.8); // not pumped: drums are gone
    place(sfx, CTA, r, 0.6, 0.8);
    place(send, CTA, l, 0.5, -0.5);
    place(send, CTA, r, 0.5, 0.5);
    place(sfx, CTA, bassNote(36, len), 0.32);
    place(sfx, CTA, bassNote(24, len), 0.25);
  }

  // Bass: held root in the hook, eighths (root / octave) in the groove.
  place(music, 0, bassNote(chordAt(0).root, GROOVE_IN + 0.05), 0.3);
  for (let t = GROOVE_IN; t < DROP - 0.01; t += BEAT / 2) {
    const n = Math.round((t - GROOVE_IN) / (BEAT / 2));
    place(music, t, bassNote(chordAt(t).root + (n % 4 === 3 ? 12 : 0), 0.22), 0.34);
  }

  // Drums.
  for (let t = GROOVE_IN; t < DROP - 0.01; t += BEAT) {
    place(drums, t, K, 0.85);
    kicks.push(t);
    const beatInBar = Math.round((t % BAR) / BEAT);
    if (beatInBar === 1 || beatInBar === 3) {
      const c = clap();
      place(drums, t, c, 0.32, 0.05);
      place(send, t, c, 0.35);
    }
    place(drums, t + BEAT / 2, hat(beatInBar === 3), 0.16, 0.3);
    if (t >= START.proventos) {
      place(drums, t + BEAT / 4, hat(), 0.06, -0.35);
      place(drums, t + (3 * BEAT) / 4, hat(), 0.06, -0.35);
    }
  }
  // Fill into the payoff, crash on it.
  for (let i = 0; i < 8; i++) {
    const t = START.payoff - BEAT * 2 + (i * BEAT) / 4;
    const c = clap();
    place(drums, t, c, 0.08 + i * 0.03, i % 2 ? 0.2 : -0.2);
    place(send, t, c, 0.1);
  }
  place(drums, START.payoff, crash(), 0.22);
  place(send, START.payoff, crash(), 0.3);

  // Arp: eighths over the chord from the comparison scene, sixteenths in the payoff.
  for (let t = START.rentabilidade; t < DROP - 0.01; ) {
    const fast = t >= START.payoff;
    const n = Math.round((t - START.rentabilidade) / (BEAT / 4));
    const notes = chordAt(t).pad;
    const m = notes[[0, 2, 1, 3, 2, 1][n % 6] % notes.length] + 12;
    const p = pluck(m);
    place(music, t, p, fast ? 0.12 : 0.1, n % 2 ? 0.45 : -0.45);
    place(send, t, p, 0.25);
    t += fast ? BEAT / 4 : BEAT / 2;
  }

  // Into the CTA: riser, drop, then the hit.
  place(sfx, DROP - 0.5, riser(1.0), 0.28);
  place(drums, CTA, impact(), 0.75);
  place(send, CTA, impact(), 0.45);

  // ---- sound effects on picture ----
  const sweep = (t: number) => -0.7 + 1.4 * Math.min(1, t / 0.5);
  // Slides: the whoosh peaks a few frames into the transition.
  place(sfx, START.carteira - 0.25, whoosh(0.7, 0.35), 0.45, sweep);
  place(sfx, START.cta - 0.25, whoosh(0.7, 0.35, 250, 3000), 0.45, (t) => -sweep(t));
  // Hard cuts: a short, quiet swish landing on the cut.
  const plan = scenesFor(format);
  for (let i = 1; i < plan.length; i++) {
    if (!plan[i - 1].slideAfter) place(sfx, plan[i].start / FPS - 0.12, whoosh(0.22, 0.12, 1500, 7000), 0.16, 0.2);
  }
  // Hook: the five chips pop in, then get pulled into the screen.
  for (let i = 0; i < 5; i++) place(sfx, at('hook', 4 + i * 3), pop(380 + i * 70), 0.22, [-0.6, 0.6, -0.5, 0.5, 0][i]);
  place(sfx, at('hook', 48), whoosh(0.35, 0.25, 3000, 600), 0.2);
  // Highlights.
  place(sfx, at('carteira', 50), blip(1320), 0.16);
  place(sfx, at('carteiras', 34), blip(1480), 0.16);
  const imposto = 'imposto' in START; // the 9:16 cut has no IR/DARF scene
  if (imposto) place(sfx, at('imposto', 20), blip(1320), 0.16);
  // Screencast clicks.
  for (const f of screencastClicks(format, 'rentabilidade', 'rentabilidade', 36, 1)) place(sfx, at('rentabilidade', f), uiClick(), 0.5);
  // The import screencast opens 8 scene frames before the first click (Features.tsx).
  for (const f of screencastClicks(format, 'importar', 'importar-abrir', 8, 2)) place(sfx, at('importar', f), uiClick(), 0.5);
  // Dividend rows arriving.
  for (let i = 0; i < 8; i++) place(sfx, at('proventos', 8 + i * 3), tick(2000 + i * 90), 0.09 * (1 - i * 0.07));
  // DARF card lifting off.
  if (imposto) {
    place(sfx, at('imposto', 34), pop(260), 0.28);
    place(sfx, at('imposto', 32), whoosh(0.3, 0.1, 800, 3500), 0.15);
    if (format === 'vertical') place(sfx, at('imposto', 50), whoosh(0.4, 0.15, 900, 2500), 0.1, sweep);
  }
  // Gain counting up (ease-out: dense first, then slower), chime when it lands.
  for (let k = 1; k <= 12; k++) {
    const x = Math.min(1, -Math.log2(1 - k / 12.5) / 10);
    place(sfx, at('payoff', 8 + 34 * x), tick(2600), 0.07);
  }
  for (const [m, d] of [[88, 0], [93, 0.06]] as const) {
    const b = bell(m);
    place(sfx, at('payoff', 42) + d, b, 0.16, d ? 0.3 : -0.3);
    place(send, at('payoff', 42) + d, b, 0.2);
  }
  // CTA: logo, URL, button.
  for (const [frame, m] of [[4, 84], [24, 88], [40, 91]] as const) {
    const b = bell(m);
    place(sfx, at('cta', frame), b, 0.12);
    place(send, at('cta', frame), b, 0.25);
  }

  // ---- mix ----
  const verb = reverb(send);
  const kickIdx = kicks.map((t) => Math.round(t * SR));
  const out = bus();
  let last = -1e9;
  let ki = 0;
  for (let j = 0; j < N; j++) {
    while (ki < kickIdx.length && kickIdx[ki] <= j) last = kickIdx[ki++];
    const duck = 1 - 0.5 * Math.exp(-(j - last) / SR / 0.1);
    const t = j / SR;
    const fadeOut = t > DUR - 2 ? Math.cos(((t - (DUR - 2)) / 2) * (Math.PI / 2)) : 1;
    for (const ch of ['L', 'R'] as const) {
      out[ch][j] = (drums[ch][j] + music[ch][j] * duck + sfx[ch][j] + verb[ch][j] * 0.6) * fadeOut;
    }
  }
  // Peak to -1 dBFS through a gentle soft clip; loudness is set by export.sh.
  let peak = 0;
  for (let j = 0; j < N; j++) peak = Math.max(peak, Math.abs(out.L[j]), Math.abs(out.R[j]));
  const pre = 1.4 / peak;
  const post = 0.89 / Math.tanh(1.4);
  for (let j = 0; j < N; j++) {
    out.L[j] = Math.tanh(out.L[j] * pre) * post;
    out.R[j] = Math.tanh(out.R[j] * pre) * post;
  }
  return out;
}

function writeWav(path: string, b: Bus) {
  const data = Buffer.alloc(N * 8);
  for (let j = 0; j < N; j++) {
    data.writeFloatLE(b.L[j], j * 8);
    data.writeFloatLE(b.R[j], j * 8 + 4);
  }
  const h = Buffer.alloc(44);
  h.write('RIFF', 0);
  h.writeUInt32LE(36 + data.length, 4);
  h.write('WAVEfmt ', 8);
  h.writeUInt32LE(16, 16);
  h.writeUInt16LE(3, 20); // IEEE float
  h.writeUInt16LE(2, 22);
  h.writeUInt32LE(SR, 24);
  h.writeUInt32LE(SR * 8, 28);
  h.writeUInt16LE(8, 32);
  h.writeUInt16LE(32, 34);
  h.write('data', 36);
  h.writeUInt32LE(data.length, 40);
  writeFileSync(path, Buffer.concat([h, data]));
}

const outDir = new URL('../out/audio/', import.meta.url);
mkdirSync(outDir, {recursive: true});
for (const format of ['landscape', 'vertical'] as const) {
  console.log(format, 'scene starts (s):', timeline(format));
  writeWav(new URL(`promo-${format}.wav`, outDir).pathname, render(format));
  console.log(`out/audio/promo-${format}.wav`, 'import clicks (scene frames):', screencastClicks(format, 'importar', 'importar-abrir', 8, 2).map((f) => +f.toFixed(1)));
}
