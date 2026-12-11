import {AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';
import {theme} from '../lib/theme';

/** Black, like the app, with a faint blue glow that drifts slowly and a fine
 * grid: depth without competing with the UI. The drift is the one place a
 * slow, looping ease is allowed (motion-design-ui §1). */
export const Background: React.FC<{glow?: number}> = ({glow = 0.14}) => {
  const frame = useCurrentFrame();
  const {durationInFrames, width, height} = useVideoConfig();
  const t = interpolate(frame, [0, durationInFrames], [0, 1], {easing: Easing.inOut(Easing.sin)});
  const cx = 50 + 8 * Math.sin(t * Math.PI);
  const cy = (height > width ? 55 : 60) - 6 * t;

  return (
    <AbsoluteFill style={{backgroundColor: theme.bg}}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 60% 50% at ${cx}% ${cy}%, rgba(31,111,235,${glow}), transparent 70%)`,
        }}
      />
      <AbsoluteFill
        style={{
          opacity: 0.035,
          backgroundImage:
            'linear-gradient(#fff 1px, transparent 1px), linear-gradient(90deg, #fff 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          maskImage: 'radial-gradient(ellipse at 50% 50%, #000 30%, transparent 75%)',
        }}
      />
    </AbsoluteFill>
  );
};
