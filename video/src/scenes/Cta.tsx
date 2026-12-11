import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {Background} from '../components/Background';
import {LogoMark} from '../components/parts';
import {SPRING_HEAVY, SPRING_POP, SPRING_SNAPPY} from '../lib/springs';
import {theme, type Format} from '../lib/theme';

/** 9 · CTA: one entrance with stagger (logo → line → URL → button), then
 * still, so the URL can be read for 3+ s. Text from the landing page. */
export const Cta: React.FC<{format: Format}> = ({format}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const vertical = format === 'vertical';
  const enter = (delay: number, config = SPRING_SNAPPY) => spring({frame, fps, delay, config});
  const rise = (p: number, px = 40) => ({
    opacity: interpolate(p, [0, 0.35], [0, 1], {extrapolateRight: 'clamp'}),
    transform: `translateY(${interpolate(p, [0, 1], [px, 0])}px) scale(${interpolate(p, [0, 1], [0.94, 1])})`,
  });
  const logo = enter(4, SPRING_HEAVY);
  const line = enter(14);
  const url = enter(24, SPRING_POP);
  const underline = enter(34);
  const button = enter(40);

  return (
    <AbsoluteFill>
      <Background glow={0.22} />
      <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', fontFamily: theme.font, color: theme.text, textAlign: 'center', padding: vertical ? '250px 80px' : 80, gap: vertical ? 48 : 40}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 28, ...rise(logo, 60)}}>
          <LogoMark size={vertical ? 120 : 110} />
          <span style={{fontSize: vertical ? 88 : 84, fontWeight: 800, letterSpacing: '-0.03em'}}>InvestTrack</span>
        </div>
        <div style={{fontSize: vertical ? 48 : 44, fontWeight: 500, color: theme.muted, maxWidth: vertical ? 900 : 1300, lineHeight: 1.25, ...rise(line)}}>
          Sua carteira, sua rentabilidade e seu imposto num lugar só.
        </div>
        <div style={{position: 'relative', fontSize: vertical ? 84 : 76, fontWeight: 800, letterSpacing: '-0.02em', ...rise(url)}}>
          investtrack.online
          <div style={{position: 'absolute', left: 0, right: 0, bottom: -10, height: 8, borderRadius: 4, background: theme.primary, transformOrigin: 'left center', transform: `scaleX(${underline})`}} />
        </div>
        {!vertical && (
          <div style={{marginTop: 16, padding: '22px 44px', borderRadius: 14, background: theme.primary, color: '#fff', fontSize: 36, fontWeight: 600, boxShadow: '0 20px 50px -10px rgba(31,111,235,0.55)', ...rise(button)}}>
            Criar conta grátis
          </div>
        )}
        {vertical && (
          <div style={{fontSize: 44, fontWeight: 600, color: theme.positive, ...rise(button)}}>Grátis</div>
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
