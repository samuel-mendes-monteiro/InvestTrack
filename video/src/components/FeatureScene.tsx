import {AbsoluteFill} from 'remotion';
import type {Format} from '../lib/theme';
import {Background} from './Background';
import {Device} from './Device';
import {KineticText} from './KineticText';
import {SceneLayout, titleSize} from './parts';

/** The shape of every feature scene: benefit on top, the app below doing it,
 * and optional layers over everything (floating cards, numbers). */
export const FeatureScene: React.FC<{
  format: Format;
  title: string[];
  rest?: {x: number; y: number};
  overlay?: React.ReactNode;
  children: React.ReactNode;
}> = ({format, title, rest, overlay, children}) => (
  <AbsoluteFill>
    <Background />
    <SceneLayout format={format} title={<KineticText size={titleSize(format)} lines={title} lineDelays={[0, 8]} />}>
      <Device format={format} rest={rest}>
        {children}
      </Device>
    </SceneLayout>
    {overlay && <AbsoluteFill>{overlay}</AbsoluteFill>}
  </AbsoluteFill>
);
