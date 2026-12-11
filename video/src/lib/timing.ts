// Scene durations from video/STORYBOARD.md (v2). Every number of frames in the
// video comes from here, so the storyboard and the render never disagree.
// No Remotion imports: scripts/audio.ts reads this file in Node too.
export const FPS = 30;
export const sec = (s: number) => Math.round(s * FPS);

export type SceneId = 'hook' | 'carteira' | 'carteiras' | 'rentabilidade' | 'proventos' | 'importar' | 'imposto' | 'payoff' | 'cta';
export type TimingFormat = 'landscape' | 'vertical';

/** Scenes in order, per format. The 9:16 cut drops IR/DARF and gives its
 * 3.5 s to the others, in half beats (0.5 s at 120 BPM). Importar stays at
 * 3.5 s: at 2x its screencast has no more material. */
const SCENES: Record<TimingFormat, [SceneId, number][]> = {
  landscape: [
    ['hook', sec(3)],
    ['carteira', sec(3)],
    ['carteiras', sec(3.5)],
    ['rentabilidade', sec(3.5)],
    ['proventos', sec(3)],
    ['importar', sec(3.5)],
    ['imposto', sec(3.5)],
    ['payoff', sec(3)],
    ['cta', sec(5)],
  ],
  vertical: [
    ['hook', sec(3)],
    ['carteira', sec(3.5)],
    ['carteiras', sec(4.5)],
    ['rentabilidade', sec(4)],
    ['proventos', sec(3.5)],
    ['importar', sec(3.5)],
    ['payoff', sec(3.5)],
    ['cta', sec(5.5)],
  ],
};

/** Slide between Hook→Carteira and Payoff→CTA; the features cut on the beat. */
export const TRANSITION = sec(0.5);
export const SLIDE_AFTER: SceneId[] = ['hook', 'payoff'];

export type ScenePlan = {id: SceneId; duration: number; start: number; slideAfter: boolean};

/** Scenes with their start frame in the final video (slides overlap). */
export function scenesFor(format: TimingFormat): ScenePlan[] {
  let start = 0;
  return SCENES[format].map(([id, duration], i, all) => {
    const slideAfter = SLIDE_AFTER.includes(id) && i < all.length - 1;
    const plan = {id, duration, start, slideAfter};
    start += duration - (slideAfter ? TRANSITION : 0);
    return plan;
  });
}

export const totalFrames = (format: TimingFormat) => {
  const last = scenesFor(format).at(-1)!;
  return last.start + last.duration; // 900 = 30 s in both
};
