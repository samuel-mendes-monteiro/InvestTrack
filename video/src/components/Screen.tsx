import {Img, OffthreadVideo, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {PAGE, type Box} from '../lib/captures';
import {SPRING_CAMERA} from '../lib/springs';
import {theme, type Format} from '../lib/theme';
import {SCREEN} from './Device';

export type CameraMove = {
  /** Frame (in the scene) where the move starts. */
  at: number;
  /** Page point to center the zoom on, in CSS px of the page. */
  x: number;
  y: number;
  scale: number;
};

type Props = {
  format: Format;
  /** A screenshot (staticFile url) or a screencast. */
  src: string;
  video?: {trimBefore: number; playbackRate?: number};
  /** Page scroll in CSS px: [frame, value] keys, moved with a camera spring. */
  scroll?: [number, number][];
  /** Zoom-ins (and -outs: scale 1) in order. */
  camera?: CameraMove[];
  /** Outline that lights up around a page box. */
  highlight?: {box: Box; at: number; pad?: number};
  /** Things drawn on the page, in page CSS px (e.g. RowReveal). */
  children?: React.ReactNode;
};

/** The device's screen: a capture seen through a camera that scrolls and
 * zooms with springs (motion-design-ui §5). Everything is in page CSS pixels,
 * so anchors from layout.json can be used as they are. */
export const Screen: React.FC<Props> = ({format, src, video, scroll = [], camera = [], highlight, children}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const page = PAGE[format];
  const k = SCREEN[format].width / page.width; // video px per page CSS px

  const scrollY = springSteps(frame, fps, scroll, 0);
  // Camera: blend from one move to the next with a camera spring.
  let cam = {x: page.width / 2, y: scrollY + page.height / 2, scale: 1};
  for (const move of camera) {
    const p = spring({frame, fps, delay: move.at, config: SPRING_CAMERA});
    cam = {
      // On a phone the page fills the width: an off-center zoom cuts the rows'
      // ends, so the camera only moves vertically there.
      x: interpolate(p, [0, 1], [cam.x, format === 'vertical' ? page.width / 2 : move.x]),
      y: interpolate(p, [0, 1], [cam.y, move.y]),
      scale: interpolate(p, [0, 1], [cam.scale, move.scale]),
    };
  }
  // Keep the zoomed point centered without showing past the page edges.
  const vx = page.width / 2, vy = page.height / 2;
  const tx = clamp(vx - cam.x * cam.scale, page.width - page.width * cam.scale, 0);
  const ty = clamp(vy - (cam.y - scrollY) * cam.scale, page.height - page.height * cam.scale, 0);

  return (
    <div style={{width: SCREEN[format].width, height: SCREEN[format].height, overflow: 'hidden', position: 'relative', background: theme.bg}}>
      <div
        style={{
          position: 'absolute', left: 0, top: 0, width: page.width * k,
          transformOrigin: '0 0',
          transform: `translate(${tx * k}px, ${ty * k}px) scale(${cam.scale})`,
        }}
      >
        <div style={{position: 'relative', transform: `translateY(${-scrollY * k}px)`}}>
          {video ? (
            <OffthreadVideo src={src} muted trimBefore={video.trimBefore} playbackRate={video.playbackRate ?? 1}
              style={{width: page.width * k, height: page.height * k, display: 'block'}} />
          ) : (
            <Img src={src} style={{width: page.width * k, display: 'block'}} />
          )}
          <div style={{position: 'absolute', inset: 0, transform: `scale(${k})`, transformOrigin: '0 0'}}>
            {children}
            {highlight && <Highlight {...highlight} />}
          </div>
        </div>
      </div>
    </div>
  );
};

const Highlight: React.FC<{box: Box; at: number; pad?: number}> = ({box, at, pad = 8}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const p = spring({frame, fps, delay: at, config: {damping: 14, stiffness: 180, mass: 0.9}});
  return (
    <div
      style={{
        position: 'absolute', left: box.x - pad, top: box.y - pad, width: box.width + 2 * pad, height: box.height + 2 * pad,
        borderRadius: 10, border: `2px solid ${theme.primary}`,
        boxShadow: `0 0 0 4px rgba(31,111,235,0.18), 0 0 24px rgba(31,111,235,0.45)`,
        opacity: Math.min(1, p), transform: `scale(${interpolate(p, [0, 1], [1.08, 1])})`,
      }}
    />
  );
};

/** Value at `frame` of a sequence of [frame, value] keys joined by springs. */
export function springSteps(frame: number, fps: number, keys: [number, number][], initial: number) {
  let v = initial;
  for (const [at, target] of keys) {
    const p = spring({frame, fps, delay: at, config: SPRING_CAMERA});
    v = interpolate(p, [0, 1], [v, target]);
  }
  return v;
}

const clamp = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v));
