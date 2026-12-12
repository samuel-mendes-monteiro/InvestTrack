import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useTreasury, useTreasuryHistory, type Schemas, type TreasuryPurchase } from '../api/queries'
import { Metric } from '../components/Metric'
import { brDate, pct, quantity, sumDecimals, todayIso, toneOf } from '../format'
import { usePrivateFormat } from '../privacy'
import { payingInstallments, rateText } from './rate'
import { usePurchaseActions } from './usePurchaseActions'

type Period = '1M' | '6M' | '1Y' | 'BUY'

const PERIODS: { value: Period; label: string; name: string }[] = [
  { value: '1M', label: '1M', name: 'Último mês' },
  { value: '6M', label: '6M', name: 'Últimos 6 meses' },
  { value: '1Y', label: '1A', name: 'Último ano' },
  { value: 'BUY', label: 'Desde a compra', name: 'Desde a primeira compra deste título' },
]

const MONTHS: Record<Exclude<Period, 'BUY'>, number> = { '1M': 1, '6M': 6, '1Y': 12 }

type TitleKey = { kind: Schemas['TitleKind']; maturity: string; label: string }
const keyOf = (t: { kind: string; maturity: string }) => `${t.kind}|${t.maturity}`

/** The first day of the chart: some months back, or the first purchase of the title. */
function sinceOf(period: Period, purchases: TreasuryPurchase[]): string {
  if (period === 'BUY') return purchases.map((p) => p.start).sort()[0]
  const d = new Date()
  d.setMonth(d.getMonth() - MONTHS[period])
  return todayIso(d)
}

const negate = (v: string) => (v.startsWith('-') ? v.slice(1) : `-${v}`)

/**
 * Tesouro Direto: what each purchase is worth against what was paid, and how
 * the Tesouro's buy-back price of each title moved (a day, 30 days, a year,
 * and on a chart). A price that falls is the rate that rose: the value marks
 * to market every day, even if the title pays its rate at maturity.
 */
export function TreasuryPage() {
  const { brl } = usePrivateFormat()
  const purchases = useTreasury()
  const [chosen, setChosen] = useState<string | null>(null)
  const [period, setPeriod] = useState<Period>('BUY')

  const all = purchases.data ?? []
  const held = all.filter((t) => t.status === 'ACTIVE')
  const titles: TitleKey[] = [...new Map(held.map((t) => [keyOf(t), t])).values()].map((t) => ({
    kind: t.kind,
    maturity: t.maturity,
    label: t.label,
  }))
  const title = titles.find((t) => keyOf(t) === chosen) ?? titles[0] ?? null
  const ofTitle = title ? held.filter((t) => keyOf(t) === keyOf(title)) : []
  const since = title ? sinceOf(period, ofTitle) : todayIso()
  const history = useTreasuryHistory(title, since)
  const actions = usePurchaseActions(all)

  if (purchases.isPending) return <p className="muted">Carregando o Tesouro…</p>
  if (purchases.isError) return <p className="alert error">{purchases.error.message}</p>

  if (!all.length) {
    return (
      <div className="page">
        <section className="card">
          <h2>Tesouro Direto</h2>
          <p className="muted">
            Nenhuma compra registrada. Use o botão <strong>Nova operação</strong> e escolha <em>Tesouro Direto</em>.
          </p>
        </section>
      </div>
    )
  }

  const sum = (key: 'principal' | 'gross' | 'net') => {
    const values = held.map((t) => t[key])
    return values.every((v) => v != null) ? sumDecimals(values as string[]) : null
  }
  const principal = sum('principal')
  const gross = sum('gross')
  const result = gross != null && principal != null ? sumDecimals([gross, negate(principal)]) : null
  const today = todayIso()
  const paying = held.filter((t) => payingInstallments(t, today))

  return (
    <div className="page">
      {all.some((t) => t.as_of == null) && (
        <p className="alert warning" role="status">
          Baixando os preços do Tesouro. Os valores aparecem sozinhos em instantes.
        </p>
      )}
      {paying.length > 0 && (
        <p className="alert warning">
          {[...new Set(paying.map((t) => t.label))].join(', ')} já paga parcelas mensais, que o app ainda não conta: o
          preço cai a cada parcela paga, e o valor e a rentabilidade aparecem menores do que são.
        </p>
      )}

      <div className="metrics">
        <Metric label="Aplicado" value={brl(principal)} help="Pago pelos títulos que você ainda tem." />
        <Metric
          label="Valor líquido"
          value={brl(sum('net'))}
          help="Se vendesse hoje ao Tesouro: já descontados custódia, IOF e IR."
        />
        <Metric
          label="Resultado bruto"
          value={brl(result)}
          tone={toneOf(result)}
          help="Valor pelo preço de recompra de hoje menos o que foi pago, antes de custódia e impostos."
        />
      </div>

      {title && (
        <section className="card chart-card" aria-labelledby="treasury-chart-title">
          <div className="card-head">
            <h2 id="treasury-chart-title">
              {titles.length > 1 ? (
                <select
                  aria-label="Título"
                  value={keyOf(title)}
                  onChange={(e) => setChosen(e.target.value)}
                >
                  {titles.map((t) => (
                    <option key={keyOf(t)} value={keyOf(t)}>
                      {t.label}
                    </option>
                  ))}
                </select>
              ) : (
                title.label
              )}
            </h2>
            <div className="segmented-buttons" role="group" aria-label="Período">
              {PERIODS.map((p) => (
                <button key={p.value} aria-pressed={period === p.value} title={p.name} onClick={() => setPeriod(p.value)}>
                  {p.label}
                </button>
              ))}
            </div>
          </div>
          {history.isError && <p className="alert error">{history.error.message}</p>}
          {history.data && (
            <>
              <ul className="treasury-changes" aria-label="Variação do preço">
                <Change label="No dia" value={history.data.changes.day} />
                <Change label="30 dias" value={history.data.changes.month} />
                <Change label="12 meses" value={history.data.changes.year} />
              </ul>
              <PriceChart points={history.data.points} purchases={ofTitle} />
            </>
          )}
          <p className="chart-note">
            Preço de recompra (PU de venda) publicado pelo Tesouro, por título. Quando a taxa do mercado sobe, o preço
            cai, e vice-versa: quem leva até o vencimento recebe a taxa da compra. As linhas tracejadas são os preços
            que você pagou.
          </p>
        </section>
      )}

      <section className="card" aria-labelledby="purchases-title">
        <div className="card-head">
          <h2 id="purchases-title">Suas compras</h2>
        </div>
        {actions.error}
        <div className="table-wrap">
          <table className="data compact-table" aria-label="Suas compras">
            <thead>
              <tr>
                <th>Título</th>
                <th className="num">Qtd.</th>
                <th className="num">Preço pago</th>
                <th className="num">Preço hoje</th>
                <th className="num">Variação</th>
                <th className="num">Líquido</th>
                <th>
                  <span className="sr-only">Ações</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {all.map((t) => (
                <tr key={t.id}>
                  <th scope="row">
                    {t.status === 'ACTIVE' ? (
                      <button className="link" onClick={() => setChosen(keyOf(t))}>
                        {t.label}
                      </button>
                    ) : (
                      t.label
                    )}
                    {t.status !== 'ACTIVE' && (
                      <span className="chip">{t.status === 'SOLD' ? 'Vendido' : 'Vencido'}</span>
                    )}
                    <span className="cell-note">
                      {[brDate(t.start), rateText(t.kind, t.rate)].filter(Boolean).join(' · ')}
                    </span>
                  </th>
                  <td className="num">{quantity(t.quantity)}</td>
                  <td className="num">{brl(t.unit_price)}</td>
                  <td className="num">{brl(t.price)}</td>
                  <td className={`num ${toneOf(t.gross_return) ?? ''}`}>{pct(t.gross_return)}</td>
                  <td className="num">{brl(t.net)}</td>
                  <td>{actions.buttons(t)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {all.some((t) => t.as_of) && (
          <p className="muted small">
            Preços de {brDate(all.find((t) => t.as_of)!.as_of!)}, o último dia publicado pelo Tesouro. Variação: preço de
            hoje contra o preço pago, antes de custódia e impostos.
          </p>
        )}
      </section>

      <Coupons purchases={all} />
      {actions.dialog}
    </div>
  )
}

/**
 * The semiannual interest (coupons) paid by the titles *com Juros
 * Semestrais*, newest first, with the income tax withheld on each.
 */
function Coupons({ purchases }: { purchases: TreasuryPurchase[] }) {
  const { brl } = usePrivateFormat()
  const paid = purchases
    .flatMap((t) => t.coupons.map((c) => ({ ...c, label: t.label, key: `${t.id}-${c.date}` })))
    .sort((a, b) => b.date.localeCompare(a.date))
  if (!paid.length) return null
  const net = sumDecimals(paid.map((c) => c.net))

  return (
    <section className="card" aria-labelledby="coupons-title">
      <div className="card-head">
        <h2 id="coupons-title">Juros recebidos</h2>
      </div>
      <div className="table-wrap">
        <table className="data compact-table" aria-label="Juros recebidos">
          <thead>
            <tr>
              <th>Data</th>
              <th>Título</th>
              <th className="num">Qtd.</th>
              <th className="num">Bruto</th>
              <th className="num">IR</th>
              <th className="num">Líquido</th>
            </tr>
          </thead>
          <tbody>
            {paid.map((c) => (
              <tr key={c.key}>
                <td>{brDate(c.date)}</td>
                <th scope="row">
                  {c.label}
                  {c.estimated && (
                    <span className="chip" title="Usa um IPCA ainda não publicado: o valor pode mudar um pouco.">
                      estimativa
                    </span>
                  )}
                </th>
                <td className="num">{quantity(c.quantity)}</td>
                <td className="num">{brl(c.gross)}</td>
                <td className="num">{brl(c.ir)}</td>
                <td className="num">{brl(c.net)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        {brl(net)} líquidos no total. O IR é retido sobre o cupom inteiro, pela alíquota dos dias desde a compra; o Tesouro
        desconta do primeiro cupom os juros que já tinham corrido na compra, então o IR dele aqui sai um pouco maior.
      </p>
    </section>
  )
}

function Change({ label, value }: { label: string; value: string | null }) {
  return (
    <li>
      <span className="muted">{label}</span>
      <span className={toneOf(value) ?? undefined}>{pct(value)}</span>
    </li>
  )
}

function PriceChart({ points, purchases }: { points: Schemas['TreasuryPricePoint'][]; purchases: TreasuryPurchase[] }) {
  const { brl } = usePrivateFormat()
  if (!points.length) return <p className="muted">Sem preços no período.</p>
  // Number() only for drawing; the tooltip shows the API's exact strings.
  const data = points.map((p) => ({ date: p.date, price: Number(p.pu_sell), exact: p }))
  const paid = [...new Set(purchases.map((p) => p.unit_price))]
  const values = [...data.map((d) => d.price), ...paid.map(Number)]
  const pad = (Math.max(...values) - Math.min(...values)) * 0.05 || 1
  return (
    <div className="chart" aria-hidden="true">
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis
            dataKey="date"
            tickLine={false}
            axisLine={false}
            stroke="var(--muted)"
            minTickGap={48}
            tickFormatter={(d: string) => brDate(d).slice(3)}
          />
          <YAxis
            tickLine={false}
            axisLine={false}
            stroke="var(--muted)"
            width={72}
            domain={[Math.min(...values) - pad, Math.max(...values) + pad]}
            tickFormatter={(v: number) => Math.round(v).toLocaleString('pt-BR')}
          />
          <Tooltip
            contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }}
            labelStyle={{ color: 'var(--text)' }}
            labelFormatter={(d) => brDate(String(d))}
            formatter={(_v, _name, item) => {
              const p = item.payload.exact as Schemas['TreasuryPricePoint']
              const rate = p.rate_sell == null ? '' : ` (taxa ${quantity(p.rate_sell)}%)`
              return [`${brl(p.pu_sell)}${rate}`, 'Preço']
            }}
          />
          {paid.map((price) => (
            <ReferenceLine key={price} y={Number(price)} stroke="var(--muted)" strokeDasharray="4 4" />
          ))}
          <Line
            type="monotone"
            dataKey="price"
            name="Preço"
            stroke="var(--chart-1)"
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
