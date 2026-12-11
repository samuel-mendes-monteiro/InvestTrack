// Small pieces shared by the scenes.
import {AbsoluteFill, Easing, Img, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {SPRING_CAMERA, SPRING_HEAVY, SPRING_SNAPPY} from '../lib/springs';
import {theme, type Format} from '../lib/theme';
import type {Box} from '../lib/captures';

/** Title on top, device below, in the safe areas of each format
 * (vertical: 250 px kept clear at the top for the app's UI). */
export const SceneLayout: React.FC<{format: Format; title: React.ReactNode; children: React.ReactNode}> = ({format, title, children}) => {
  const vertical = format === 'vertical';
  return (
    <AbsoluteFill>
      <div style={{position: 'absolute', left: 80, right: 80, top: vertical ? 250 : 56, height: vertical ? 280 : 130, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
        {title}
      </div>
      <div style={{position: 'absolute', left: 0, right: 0, top: vertical ? 560 : 205, display: 'flex', justifyContent: 'center'}}>
        {children}
      </div>
    </AbsoluteFill>
  );
};

export const titleSize = (format: Format) => (format === 'vertical' ? 84 : 72);

/** A number counting up to `text` (e.g. "+R$ 12.563,38"), easing out like a
 * slot machine stopping; tabular figures so the digits don't jitter. */
export const CountUp: React.FC<{text: string; at: number; duration?: number; style?: React.CSSProperties}> = ({text, at, duration = 30, style}) => {
  const frame = useCurrentFrame();
  const match = text.match(/^(.*?)([\d.]+,\d+)(.*)$/);
  if (!match) return <span style={style}>{text}</span>;
  const [, prefix, digits, suffix] = match;
  const target = Number(digits.replaceAll('.', '').replace(',', '.'));
  const decimals = digits.split(',')[1].length;
  const p = interpolate(frame, [at, at + duration], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.exp)});
  const value = (target * p).toLocaleString('pt-BR', {minimumFractionDigits: decimals, maximumFractionDigits: decimals});
  return <span style={{fontVariantNumeric: 'tabular-nums', ...style}}>{prefix}{value}{suffix}</span>;
};

/** A crop of a capture lifted off the screen as a floating card. */
/** With `pan`, the crop is shown larger than the card and slides sideways
 * until `cell` (e.g. the DARF value) is centered: for rows wider than a phone. */
export const PopCard: React.FC<{
  src: string;
  width: number;
  at: number;
  pan?: {row: Box; cell: Box; scale: number; at: number};
  style?: React.CSSProperties;
}> = ({src, width, at, pan, style}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const p = spring({frame, fps, delay: at, config: SPRING_HEAVY});
  const inner = width - 36; // minus padding
  const imgWidth = pan ? pan.row.width * pan.scale : inner;
  const panTo = pan
    ? Math.max(inner - imgWidth, Math.min(0, inner / 2 - (pan.cell.x + pan.cell.width / 2 - pan.row.x) * pan.scale))
    : 0;
  const x = pan ? interpolate(spring({frame, fps, delay: pan.at, config: SPRING_CAMERA}), [0, 1], [0, panTo]) : 0;
  return (
    <div
      style={{
        width, padding: 18, borderRadius: 20, background: theme.surface, border: `1px solid ${theme.border}`,
        boxShadow: '0 50px 100px -20px rgba(0,0,0,0.8), 0 0 0 1px rgba(31,111,235,0.35), 0 0 60px rgba(31,111,235,0.25)',
        opacity: interpolate(p, [0, 0.3], [0, 1], {extrapolateRight: 'clamp'}),
        transform: `perspective(1800px) translateY(${interpolate(p, [0, 1], [120, 0])}px) rotateX(${interpolate(p, [0, 1], [18, 0])}deg) scale(${interpolate(p, [0, 1], [0.85, 1])})`,
        ...style,
      }}
    >
      <div style={{overflow: 'hidden', borderRadius: 8}}>
        <Img src={src} style={{width: imgWidth, display: 'block', transform: `translateX(${x}px)`}} />
      </div>
    </div>
  );
};

/** Covers rows of a captured table and uncovers them one by one, so a still
 * list looks like items arriving. Drawn in page CSS px inside <Screen>. */
export const RowReveal: React.FC<{first: Box; rows: number; at: number; stagger?: number; color?: string}> = ({first, rows, at, stagger = 3, color = theme.bg}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  return (
    <>
      {Array.from({length: rows}, (_, i) => {
        const p = spring({frame, fps, delay: at + i * stagger, config: SPRING_SNAPPY});
        return (
          <div
            key={i}
            style={{
              position: 'absolute', left: first.x - 4, width: first.width + 8, top: first.y + i * first.height, height: first.height + 1,
              background: color, transformOrigin: 'right center', transform: `scaleX(${Math.max(0, 1 - p)})`,
            }}
          />
        );
      })}
    </>
  );
};

/** InvestTrack's mark, as in web/src/components/Icons.tsx. */
export const LogoMark: React.FC<{size: number}> = ({size}) => (
  <svg viewBox="0 0 24 24" width={size} height={size}>
    <rect width="24" height="24" rx="6" fill={theme.primary} />
    <path d="m6 15 4-4 3 3 5-6" fill="none" stroke="#ffffff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

/** Pill with a colored dot: the asset classes flying into the app in the hook. */
export const Chip: React.FC<{label: string; color: string; size: number}> = ({label, color, size}) => (
  <div
    style={{
      display: 'inline-flex', alignItems: 'center', gap: size * 0.45, padding: `${size * 0.5}px ${size * 0.9}px`,
      borderRadius: 999, background: 'rgba(22,22,22,0.92)', border: `1px solid ${theme.border}`,
      boxShadow: '0 20px 40px -10px rgba(0,0,0,0.6)', fontFamily: theme.font, fontWeight: 600, fontSize: size, color: theme.text,
      whiteSpace: 'nowrap',
    }}
  >
    <span style={{width: size * 0.55, height: size * 0.55, borderRadius: 999, background: color}} />
    {label}
  </div>
);
