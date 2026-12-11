import {TransitionSeries, springTiming} from '@remotion/transitions';
import {slide} from '@remotion/transitions/slide';
import {AbsoluteFill} from 'remotion';
import {z} from 'zod';
import {TRANSITION, scenesFor, type SceneId} from './lib/timing';
import {theme, type Format} from './lib/theme';
import {Hook} from './scenes/Hook';
import {Carteira, Carteiras, Importar, Imposto, Proventos, Rentabilidade} from './scenes/Features';
import {Payoff} from './scenes/Payoff';
import {Cta} from './scenes/Cta';

export const promoSchema = z.object({
  format: z.enum(['landscape', 'vertical']).describe('16:9 or 9:16 layout'),
});

const slideIn = (after: SceneId, direction: 'from-right' | 'from-bottom') => (
  <TransitionSeries.Transition key={`${after}-slide`} presentation={slide({direction})} timing={springTiming({config: {damping: 200}, durationInFrames: TRANSITION})} />
);

const SCENE: Record<SceneId, {name: string; Component: React.FC<{format: Format}>}> = {
  hook: {name: 'Hook', Component: Hook},
  carteira: {name: 'Carteira', Component: Carteira},
  carteiras: {name: 'Carteiras por objetivo', Component: Carteiras},
  rentabilidade: {name: 'Rentabilidade', Component: Rentabilidade},
  proventos: {name: 'Proventos', Component: Proventos},
  importar: {name: 'Importação B3', Component: Importar},
  imposto: {name: 'IR e DARF', Component: Imposto},
  payoff: {name: 'Payoff', Component: Payoff},
  cta: {name: 'CTA', Component: Cta},
};

/** The whole promo (video/STORYBOARD.md v2). The scene list and durations
 * come from lib/timing.ts per format (the 9:16 cut has no IR/DARF scene). */
export const Promo: React.FC<z.infer<typeof promoSchema>> = ({format}) => (
  <AbsoluteFill style={{backgroundColor: theme.bg}}>
    <TransitionSeries>
      {scenesFor(format).flatMap(({id, duration, slideAfter}, i) => {
        const {name, Component} = SCENE[id];
        const seq = (
          <TransitionSeries.Sequence key={id} name={`${i + 1} ${name}`} durationInFrames={duration} premountFor={i ? 30 : 0}>
            <Component format={format} />
          </TransitionSeries.Sequence>
        );
        return slideAfter ? [seq, slideIn(id, id === 'hook' ? 'from-right' : 'from-bottom')] : [seq];
      })}
    </TransitionSeries>
  </AbsoluteFill>
);
