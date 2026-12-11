// The site's dark theme (web/src/styles/tokens.css, prefers-color-scheme: dark)
// and font. Check tokens.css before changing a color here.
import {loadFont} from '@remotion/google-fonts/Inter';

const {fontFamily} = loadFont('normal', {weights: ['400', '500', '600', '800'], subsets: ['latin']});

export const theme = {
  bg: '#000000',
  surface: '#0a0a0a',
  raised: '#161616',
  border: '#262626',
  text: '#ededed',
  muted: '#8f8f8f',
  primary: '#1f6feb',
  positive: '#3fb950',
  negative: '#f85149',
  font: fontFamily,
};

export type Format = 'landscape' | 'vertical';
