import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {Background} from '../components/Background';
import {Device} from '../components/Device';
import {KineticText} from '../components/KineticText';
import {Chip, SceneLayout, titleSize} from '../components/parts';
import {Screen} from '../components/Screen';
import {capture} from '../lib/captures';
import {SPRING_EXIT, SPRING_SNAPPY} from '../lib/springs';
import {theme, type Format} from '../lib/theme';

// Scene 1 (0-3 s): the product is on screen from frame 0; the asset classes
// fly in from outside and land in it. "Todos os seus investimentos / num lugar só."
const CHIPS = [
  {label: 'Ações', color: theme.primary},
  {label: 'FIIs', color: theme.positive},
  {label: 'ETFs', color: '#d29922'},
  {label: 'Renda fixa', color: '#a371f7'},
  {label: 'Proventos', color: '#39c5cf'},
];
// Where each chip rests around the device, relative to its center.
const SPOTS = {
  landscape: [[-640, -260], [620, -220], [-700, 120], [690, 160], [-40, 380]],
  vertical: [[-290, -560], [300, -500], [-320, -160], [310, -90], [0, 240]],
};

export const Hook: React.FC<{format: Format}> = ({format}) => {
  const frame = useCurrentFrame();
  const {fps, width} = useVideoConfig();
  const vertical = format === 'vertical';
  const center = vertical ? {x: 540, y: 560 + 654} : {x: 960, y: 205 + 416};

  return (
    <AbsoluteFill>
      <Background />
      <SceneLayout
        format={format}
        title={<KineticText size={titleSize(format) + 8} lines={['Todos os seus **investimentos**', 'num lugar só.']} lineDelays={[2, 30]} />}
      >
        <Device format={format} rest={{x: 8, y: -10}}>
          <Screen format={format} src={capture(format, 'carteira')} camera={[{at: 40, x: vertical ? 180 : 960, y: vertical ? 320 : 540, scale: 1.04}]} />
        </Device>
      </SceneLayout>
      {CHIPS.map((chip, i) => {
        const [sx, sy] = SPOTS[format][i];
        const enter = spring({frame, fps, delay: 4 + i * 3, config: SPRING_SNAPPY});
        const absorb = spring({frame, fps, delay: 50 + i * 2, config: SPRING_EXIT, durationInFrames: 16});
        const from = 2.4; // start this far out, off screen
        const x = interpolate(enter, [0, 1], [sx * from, sx]) * (1 - absorb);
        const y = interpolate(enter, [0, 1], [sy * from, sy]) * (1 - absorb);
        return (
          <div
            key={chip.label}
            style={{
              position: 'absolute', left: center.x, top: center.y,
              transform: `translate(-50%, -50%) translate(${x}px, ${y}px) scale(${(0.85 + 0.15 * enter) * (1 - 0.7 * absorb)}) rotate(${(1 - enter) * (i % 2 ? 12 : -12)}deg)`,
              opacity: 1 - absorb,
            }}
          >
            <Chip label={chip.label} color={chip.color} size={width > 1500 ? 30 : 34} />
          </div>
        );
      })}
    </AbsoluteFill>
  );
};
