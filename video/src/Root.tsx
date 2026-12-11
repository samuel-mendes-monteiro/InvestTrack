import {Composition} from 'remotion';
import {Promo, promoSchema} from './Promo';
import {FPS, totalFrames} from './lib/timing';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="PromoLandscape"
      component={Promo}
      schema={promoSchema}
      width={1920}
      height={1080}
      fps={FPS}
      durationInFrames={totalFrames('landscape')}
      defaultProps={{format: 'landscape' as const}}
    />
    <Composition
      id="PromoVertical"
      component={Promo}
      schema={promoSchema}
      width={1080}
      height={1920}
      fps={FPS}
      durationInFrames={totalFrames('vertical')}
      defaultProps={{format: 'vertical' as const}}
    />
  </>
);
