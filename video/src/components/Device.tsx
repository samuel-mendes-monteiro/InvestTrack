import {Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {SPRING_HEAVY} from '../lib/springs';
import {theme, type Format} from '../lib/theme';

/** Display size of the screen inside the device, in video pixels. */
export const SCREEN = {
  landscape: {width: 1400, height: 1400 * (1080 / 1920)}, // 1400 x 787.5
  vertical: {width: 720, height: 720 * (640 / 360)}, // 720 x 1280
} as const;

type Props = {
  format: Format;
  children: React.ReactNode;
  /** Resting rotation in degrees; the device enters more tilted and settles. */
  rest?: {x: number; y: number};
  delay?: number;
};

/** Browser window (16:9) or phone (9:16) with soft 3D perspective
 * (motion-design-ui §4): enters tilted, settles with a heavy spring, then
 * drifts slowly so the frame is never still. Rotation at rest stays under
 * 12°/15° so the UI is readable. */
export const Device: React.FC<Props> = ({format, children, rest = {x: 6, y: -8}, delay = 0}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();
  const enter = spring({frame, fps, delay, config: SPRING_HEAVY});
  const drift = interpolate(frame, [0, durationInFrames], [0, 1], {easing: Easing.inOut(Easing.sin)});
  const vertical = format === 'vertical';
  const k = vertical ? 0.6 : 1; // phones tilt less

  const rotX = interpolate(enter, [0, 1], [rest.x + 10 * k, rest.x]) - 1.5 * drift;
  const rotY = interpolate(enter, [0, 1], [rest.y - 12 * k, rest.y]) + 3 * k * drift;
  const scale = interpolate(enter, [0, 1], [0.9, 1]) * (1 + 0.025 * drift);

  return (
    <div style={{perspective: 2400, perspectiveOrigin: '50% 40%'}}>
      <div
        style={{
          transform: `rotateX(${rotX}deg) rotateY(${rotY}deg) scale(${scale})`,
          transformStyle: 'preserve-3d',
        }}
      >
        {vertical ? <Phone>{children}</Phone> : <Browser>{children}</Browser>}
      </div>
    </div>
  );
};

const SHADOW = '0 60px 120px -30px rgba(0,0,0,0.75), 0 0 0 1px rgba(255,255,255,0.04), 0 30px 80px -40px rgba(31,111,235,0.35)';

const Browser: React.FC<{children: React.ReactNode}> = ({children}) => (
  <div style={{width: SCREEN.landscape.width, borderRadius: 16, overflow: 'hidden', border: `1px solid ${theme.border}`, background: theme.surface, boxShadow: SHADOW}}>
    <div style={{height: 44, display: 'flex', alignItems: 'center', gap: 8, padding: '0 18px', background: theme.raised, borderBottom: `1px solid ${theme.border}`}}>
      {['#ff5f57', '#febc2e', '#28c840'].map((c) => (
        <span key={c} style={{width: 12, height: 12, borderRadius: 6, background: c, opacity: 0.85}} />
      ))}
      <div
        style={{
          margin: '0 auto', transform: 'translateX(-30px)', padding: '6px 18px', borderRadius: 8,
          background: theme.bg, border: `1px solid ${theme.border}`, color: theme.muted, fontFamily: theme.font, fontSize: 16,
        }}
      >
        investtrack.online
      </div>
    </div>
    {children}
  </div>
);

const Phone: React.FC<{children: React.ReactNode}> = ({children}) => (
  <div style={{padding: 14, borderRadius: 64, background: '#111', border: '2px solid #2a2a2a', boxShadow: SHADOW}}>
    <div style={{position: 'relative', borderRadius: 50, overflow: 'hidden', background: theme.bg}}>
      {children}
      <div style={{position: 'absolute', top: 18, left: '50%', width: 150, height: 40, marginLeft: -75, borderRadius: 20, background: '#000'}} />
    </div>
  </div>
);
