import { Link } from 'react-router'
import { LogoMark } from '../components/Icons'

// Grouped by what people come for: follow the portfolio, deal with tax, keep it organised.
// Every line here is something the app does today: no prices, no promises.
const FEATURE_GROUPS: { title: string; features: { title: string; text: string }[] }[] = [
  {
    title: 'Acompanhar',
    features: [
      {
        title: 'Carteira',
        text: 'Posição, preço médio com taxas e resultado de cada ativo, ajustados para desdobramentos, grupamentos e bonificações.',
      },
      { title: 'Rentabilidade', text: 'Retorno ponderado pelo tempo desde a primeira operação, lado a lado com o CDI e o Ibovespa.' },
      { title: 'Patrimônio', text: 'Quanto você ganhou de fato, descontado o dinheiro que colocou.' },
      {
        title: 'Proventos',
        text: 'Dividendos, JCP e rendimentos de FIIs calculados a partir do que a B3 publica, inclusive o que ainda vai cair.',
      },
      {
        title: 'Renda fixa',
        text: 'CDB, LCI e LCA em % do CDI, prefixados ou IPCA+, com IOF e IR regressivo calculados todo dia.',
      },
    ],
  },
  {
    title: 'Imposto',
    features: [
      {
        title: 'IR mensal com DARF',
        text: 'O imposto das vendas de cada mês em operações comuns, com a isenção de R$ 20 mil em ações, o prejuízo a compensar e o DARF com código e vencimento.',
      },
      {
        title: 'Declaração anual',
        text: 'Bens e direitos, rendimentos isentos e de tributação exclusiva e a renda variável mês a mês, prontos para copiar para o programa do IRPF.',
      },
    ],
  },
  {
    title: 'Organizar',
    features: [
      { title: 'Carteiras por objetivo', text: 'Separe aposentadoria, viagem ou reserva, cada uma com sua meta e seu prazo.' },
      {
        title: 'Importação da B3',
        text: 'Traga as operações do extrato de negociação da B3 em Excel, com prévia e sem duplicar nada.',
      },
      {
        title: 'Operações como fonte única',
        text: 'O histórico de compras e vendas é a única fonte de verdade: corrigiu uma operação antiga, tudo se recalcula.',
      },
    ],
  },
]

const STEPS = [
  { title: 'Crie sua conta', text: 'Só e-mail e senha. Cada pessoa vê apenas a própria carteira.' },
  { title: 'Registre ou importe', text: 'Lance as operações à mão ou importe o extrato da B3 de uma vez.' },
  { title: 'Acompanhe', text: 'Cotações, proventos e rentabilidade se atualizam sozinhos.' },
]

// Only what the code guarantees.
const TRUST = [
  'Cada conta vê só os próprios dados.',
  'Não vendemos seus dados nem recomendamos investimentos.',
]

/** What a visitor sees before logging in: what InvestTrack is, and the way in. */
export function LandingPage() {
  return (
    <div className="landing">
      <header className="public-nav">
        <Link to="/" className="brand-link">
          <LogoMark />
          InvestTrack
        </Link>
        <nav aria-label="Seções">
          <a href="#recursos">Recursos</a>
          <a href="#como-funciona">Como funciona</a>
          <a href="#seguranca">Segurança</a>
        </nav>
        <span className="spacer" />
        <Link to="/entrar" className="button">
          Entrar
        </Link>
        <Link to="/criar-conta" className="button primary">
          Criar conta
        </Link>
      </header>

      <main>
        <section className="hero">
          <div className="hero-text">
            <p className="eyebrow">Ações, FIIs, ETFs e renda fixa da B3</p>
            <h1>Sua carteira, sua rentabilidade e seu imposto num lugar só.</h1>
            <p className="lead">
              Importe o extrato da B3 e veja posição, rentabilidade contra o CDI e o Ibovespa, proventos e o imposto do
              mês com o DARF pronto. Grátis.
            </p>
            <div className="hero-actions">
              <Link to="/criar-conta" className="button primary large">
                Criar conta grátis
              </Link>
              <Link to="/entrar" className="button large">
                Já tenho conta
              </Link>
            </div>
          </div>
          <HeroPreview />
        </section>

        <section id="video" className="landing-section" aria-labelledby="video-title">
          <h2 id="video-title">Veja em 30 segundos</h2>
          {/* preload="none": nothing is downloaded until play, only the poster. */}
          <video className="promo-video" controls preload="none" poster="/promo/poster.jpg" playsInline>
            <source src="/promo/promo.mp4" type="video/mp4" />
          </video>
        </section>

        <section id="recursos" className="landing-section" aria-labelledby="recursos-title">
          <h2 id="recursos-title">Tudo o que a planilha não faz direito</h2>
          <div className="feature-groups">
            {FEATURE_GROUPS.map((g) => (
              <section key={g.title} className="feature-group" aria-labelledby={`grupo-${g.title}`}>
                <h3 id={`grupo-${g.title}`} className="feature-group-title">
                  {g.title}
                </h3>
                {g.features.map((f) => (
                  <article key={f.title} className="feature">
                    <h4>{f.title}</h4>
                    <p className="muted">{f.text}</p>
                  </article>
                ))}
              </section>
            ))}
          </div>
        </section>

        <section id="como-funciona" className="landing-section" aria-labelledby="como-funciona-title">
          <h2 id="como-funciona-title">Como funciona</h2>
          <ol className="steps">
            {STEPS.map((s, i) => (
              <li key={s.title}>
                <span className="step-number">{i + 1}</span>
                <h3>{s.title}</h3>
                <p className="muted">{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section id="seguranca" className="landing-section" aria-labelledby="seguranca-title">
          <h2 id="seguranca-title">Segurança</h2>
          <ul className="trust-list">
            {TRUST.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </section>

        <section className="cta">
          <h2>Pronto para ver sua carteira inteira?</h2>
          <Link to="/criar-conta" className="button primary large">
            Criar conta grátis
          </Link>
        </section>
      </main>

      <footer className="landing-footer muted">
        InvestTrack · <Link to="/privacidade">Privacidade e termos</Link>
      </footer>
    </div>
  )
}

/**
 * A drawing of the Carteira screen, made of the app's own card styles. The
 * numbers are made up, so it's hidden from screen readers and marked as an example.
 */
function HeroPreview() {
  return (
    <div className="hero-preview" aria-hidden="true">
      <div className="metric metric-hero">
        <div className="metric-label">Patrimônio</div>
        <div className="metric-value">R$ 48.215,30</div>
        <div className="metric-detail">
          <span className="chip positive">+12,4%</span> desde o início
        </div>
      </div>
      <div className="preview-rows card">
        {[
          ['PETR4', 'R$ 12.480,00', '+18,2%', 'positive'],
          ['HGLG11', 'R$ 8.920,50', '-2,1%', 'negative'],
          ['IVVB11', 'R$ 7.310,00', '+9,7%', 'positive'],
        ].map(([ticker, value, change, tone]) => (
          <div key={ticker} className="preview-row">
            <strong>{ticker}</strong>
            <span>{value}</span>
            <span className={`chip ${tone}`}>{change}</span>
          </div>
        ))}
      </div>
      <span className="preview-note">Exemplo ilustrativo</span>
    </div>
  )
}
