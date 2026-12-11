import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FeatureScene} from '../components/FeatureScene';
import {CountUp} from '../components/parts';
import {Screen} from '../components/Screen';
import {anchor, capture} from '../lib/captures';
import {SPRING_SNAPPY} from '../lib/springs';
import {theme, type Format} from '../lib/theme';

/** 8 · Payoff: starts close on the gain, the number counts up big over the
 * app, then the camera pulls back to the whole screen. The value is the one
 * on the capture (layout.json), so the overlay and the screen always agree. */
export const Payoff: React.FC<{format: Format}> = ({format}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const vertical = format === 'vertical';
  const gain = anchor(format, '/patrimonio', 'gain');
  const pill = spring({frame, fps, delay: 6, config: SPRING_SNAPPY});

  return (
    <FeatureScene
      format={format}
      title={['Quanto você', '**ganhou de fato**']}
      rest={{x: 4, y: 0}}
      overlay={
        <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', paddingTop: vertical ? 520 : 260}}>
          <div
            style={{
              padding: vertical ? '28px 44px' : '26px 52px', borderRadius: 28,
              background: 'rgba(10,10,10,0.82)', border: `1px solid ${theme.border}`, backdropFilter: 'blur(14px)',
              boxShadow: '0 40px 90px -20px rgba(0,0,0,0.8), 0 0 80px rgba(63,185,80,0.18)',
              opacity: interpolate(pill, [0, 0.4], [0, 1], {extrapolateRight: 'clamp'}),
              transform: `scale(${interpolate(pill, [0, 1], [0.8, 1])})`,
              fontFamily: theme.font, fontWeight: 800, letterSpacing: '-0.03em', color: theme.positive,
              fontSize: vertical ? 104 : 120,
            }}
          >
            <CountUp text={gain.text} at={8} duration={34} />
          </div>
        </AbsoluteFill>
      }
    >
      <Screen
        format={format}
        src={capture(format, 'patrimonio')}
        camera={[
          {at: -30, x: gain.x + gain.width / 2, y: gain.y + gain.height / 2, scale: vertical ? 1.3 : 2},
          {at: 40, x: 0, y: 0, scale: 1},
        ]}
      />
    </FeatureScene>
  );
};
