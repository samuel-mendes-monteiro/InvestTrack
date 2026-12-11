import {Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {SPRING_POP} from '../lib/springs';
import {theme} from '../lib/theme';

type Props = {
  /** One string per line; **word** marks the highlighted word. */
  lines: string[];
  /** Frame each line starts at (defaults to one after the other). */
  lineDelays?: number[];
  size: number;
  stagger?: number;
  color?: string;
  accent?: string;
};

/** Word-by-word entrance (motion-design-ui §7): each word rises from behind a
 * mask with a lively spring, 4 frames after the previous one. */
export const KineticText: React.FC<Props> = ({lines, lineDelays, size, stagger = 4, color = theme.text, accent = theme.primary}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();

  return (
    <div style={{fontFamily: theme.font, fontSize: size, lineHeight: 1.12, letterSpacing: '-0.025em', textAlign: 'center', color}}>
      {lines.map((line, l) => {
        const start = lineDelays?.[l] ?? l * 10;
        return (
          <div key={l}>
            {markWords(line).map(({word, highlight}, w) => {
              const delay = start + w * stagger;
              const enter = spring({frame, fps, delay, config: SPRING_POP});
              const y = interpolate(enter, [0, 1], [0.9, 0]);
              const opacity = interpolate(frame - delay, [0, 6], [0, 1], {
                extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic),
              });
              return (
                <span key={w} style={{display: 'inline-block', overflow: 'hidden', verticalAlign: 'top', paddingBottom: '0.08em', marginRight: '0.26em'}}>
                  <span
                    style={{
                      display: 'inline-block',
                      transform: `translateY(${y * 100}%) scale(${0.92 + 0.08 * enter})`,
                      opacity,
                      fontWeight: highlight ? 800 : 700,
                      color: highlight ? accent : undefined,
                    }}
                  >
                    {word}
                  </span>
                </span>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};

/** "**cada ativo** já" -> cada/ativo highlighted, já not: ** may span words. */
function markWords(line: string) {
  let on = false;
  return line.split(' ').map((raw) => {
    if (raw.startsWith('**')) on = true;
    const highlight = on;
    if (raw.endsWith('**') && (raw.length > 2 || !raw.startsWith('**'))) on = false;
    return {word: raw.replaceAll('**', ''), highlight};
  });
}
