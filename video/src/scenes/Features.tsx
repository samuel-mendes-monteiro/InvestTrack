// Scenes 2-7: one feature each, 3-3.5 s, cut on the beat. Each one aims the
// camera at anchors measured on the captures (public/captures/*/layout.json).
import {AbsoluteFill} from 'remotion';
import {FeatureScene} from '../components/FeatureScene';
import {PopCard, RowReveal} from '../components/parts';
import {Screen} from '../components/Screen';
import {PAGE, anchor, capture, captureVideo, click} from '../lib/captures';
import {FPS} from '../lib/timing';
import type {Format} from '../lib/theme';

const center = (b: {x: number; y: number; width: number; height: number}) => ({x: b.x + b.width / 2, y: b.y + b.height / 2});

/** 2 · Carteira: scroll down to the positions, zoom on a winning stock. */
export const Carteira: React.FC<{format: Format}> = ({format}) => {
  const vertical = format === 'vertical';
  const positions = anchor(format, '/', 'positions');
  const row = anchor(format, '/', 'itsa4');
  const scrollTo = positions.y - (vertical ? 140 : 220);
  return (
    <FeatureScene format={format} title={['Preço médio e resultado', 'de **cada ativo**']} rest={{x: 4, y: -6}}>
      <Screen
        format={format}
        src={capture(format, 'carteira-full')}
        scroll={[[4, scrollTo]]}
        camera={[{at: 44, ...center(row), scale: vertical ? 1.06 : 1.6}]}
        highlight={{box: row, at: 50}}
      />
    </FeatureScene>
  );
};

/** 3 · Carteiras por objetivo: zoom on the goal wallets and their progress. */
export const Carteiras: React.FC<{format: Format}> = ({format}) => {
  const vertical = format === 'vertical';
  const wallets = anchor(format, '/', 'wallets');
  return (
    <FeatureScene format={format} title={['Uma carteira para', 'cada **objetivo**']} rest={{x: 5, y: 7}}>
      <Screen
        format={format}
        src={capture(format, 'carteira-full')}
        scroll={vertical ? [[0, wallets.y - 220]] : []}
        camera={[{at: 6, ...center(wallets), scale: vertical ? 1.06 : 1.75}]}
        highlight={{box: wallets, at: 34, pad: 10}}
      />
    </FeatureScene>
  );
};

/** 4 · Rentabilidade: the screencast, timed so the click on "1A" lands at 1.2 s. */
export const Rentabilidade: React.FC<{format: Format}> = ({format}) => {
  const card = anchor(format, '/rentabilidade?periodo=1Y', 'card');
  const clickFrame = Math.round((click(format, 'rentabilidade', 'rentabilidade').ms / 1000) * FPS);
  return (
    <FeatureScene format={format} title={['Compare com o **CDI**', 'e o Ibovespa']} rest={{x: 5, y: -9}}>
      <Screen
        format={format}
        src={captureVideo(format, 'rentabilidade')}
        video={{trimBefore: Math.max(0, clickFrame - 36)}}
        camera={[{at: 46, ...center(card), scale: format === 'vertical' ? 1.05 : 1.3}]}
      />
    </FeatureScene>
  );
};

/** 5 · Proventos: the "a receber" list arrives row by row. */
export const Proventos: React.FC<{format: Format}> = ({format}) => {
  const vertical = format === 'vertical';
  const first = anchor(format, '/proventos', 'firstRow');
  const receber = anchor(format, '/proventos', 'receber');
  const scroll = vertical ? receber.y - 120 : 0;
  const rows = Math.ceil((scroll + PAGE[format].height - first.y) / first.height) + 1;
  return (
    <FeatureScene format={format} title={['Proventos, até o que', '**ainda vai cair**']} rest={{x: 6, y: 8}}>
      <Screen
        format={format}
        src={capture(format, vertical ? 'proventos-full' : 'proventos')}
        scroll={vertical ? [[0, scroll]] : []}
        camera={[{at: 2, x: first.x + first.width / 2, y: first.y + first.height * 2.5, scale: vertical ? 1.05 : 1.45}]}
      >
        <RowReveal first={first} rows={rows} at={8} />
      </Screen>
    </FeatureScene>
  );
};

/** 6 · Importação da B3: the import screencast at 2x speed. */
export const Importar: React.FC<{format: Format}> = ({format}) => {
  const rate = 2;
  const open = Math.round((click(format, 'importar', 'importar-abrir').ms / 1000) * FPS);
  const page = PAGE[format];
  return (
    <FeatureScene format={format} title={['Importe o extrato', 'da **B3**']} rest={{x: 4, y: -7}}>
      <Screen
        format={format}
        src={captureVideo(format, 'importar')}
        video={{trimBefore: Math.max(0, open - 8 * rate), playbackRate: rate}}
        camera={[{at: 24, x: page.width / 2, y: page.height / 2, scale: format === 'vertical' ? 1.04 : 1.22}]}
      />
    </FeatureScene>
  );
};

/** 7 · IR e DARF: zoom on the month, then the DARF row lifts off as a card. */
export const Imposto: React.FC<{format: Format}> = ({format}) => {
  const vertical = format === 'vertical';
  const nov = anchor(format, '/imposto', 'nov');
  return (
    <FeatureScene
      format={format}
      title={['IR do mês e', '**DARF** prontos']}
      rest={{x: 5, y: 8}}
      overlay={
        <AbsoluteFill style={{alignItems: 'center', justifyContent: vertical ? 'flex-end' : 'center', paddingBottom: vertical ? 420 : 0, paddingTop: vertical ? 0 : 330}}>
          <PopCard
            // The phone's table scrolls sideways, so its row capture stops
            // before the DARF column: the card uses the desktop row and pans.
            src={capture('landscape', 'darf')}
            width={vertical ? 960 : 1500}
            at={34}
            pan={
              vertical
                ? {row: anchor('landscape', '/imposto', 'nov'), cell: anchor('landscape', '/imposto', 'darfCell'), scale: 2.2, at: 50}
                : undefined
            }
          />
        </AbsoluteFill>
      }
    >
      <Screen format={format} src={capture(format, 'imposto')} camera={[{at: 4, ...center(nov), scale: vertical ? 1.05 : 1.35}]} highlight={{box: nov, at: 20}} />
    </FeatureScene>
  );
};
