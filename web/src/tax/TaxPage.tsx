import { useId, useState } from 'react'
import { useFixedIncome, useMarkDarfPaid, useOperations, useTaxSettings, useTaxYear, useUnmarkDarfPaid, type TaxMonth } from '../api/queries'
import { NoticeIcon } from '../components/Icons'
import { useConfirm } from '../components/useConfirm'
import { brDate, isZero, sumDecimals, todayIso } from '../format'
import { usePrivateFormat } from '../privacy'
import { useSelectedWallet } from '../wallets/selection'
import { DeclarationTab } from './DeclarationTab'
import { OpeningBalanceDialog } from './OpeningBalanceDialog'
import { TaxMonthDetail } from './TaxMonthDetail'
import { dayMonth, EXCLUDED_NOTE, EXEMPTION_LIMIT, FEES_NOTE, MONTH_ABBR, MONTH_NAMES, SAME_DAY_NOTE, TAX_DISCLAIMER } from './labels'

type Tab = 'monthly' | 'annual'
const TABS: { value: Tab; label: string }[] = [
  { value: 'monthly', label: 'Mensal' },
  { value: 'annual', label: 'Declaração anual' },
]

const monthNumber = (m: TaxMonth) => Number(m.month.slice(5, 7))

/** Sales under the limit, with no tax: the stock exemption applied. */
function isExempt(m: TaxMonth) {
  const underLimit = sumDecimals([m.stock_sales, `-${EXEMPTION_LIMIT}`])
  return !isZero(m.stock_sales) && (underLimit.startsWith('-') || isZero(underLimit)) && isZero(m.comum_tax)
}

/** What the Comum column says: the tax, "isento", or that the month closed at a loss. */
function comumCell(m: TaxMonth, brl: (v: string) => string) {
  if (!isZero(m.comum_tax)) return brl(m.comum_tax)
  if (m.comum_result.startsWith('-')) return 'prejuízo'
  return isExempt(m) ? 'isento' : '—'
}

const hasActivity = (m: TaxMonth) => [m.stock_sales, m.comum_result, m.fii_result, m.darf].some((v) => !isZero(v))

export function TaxPage() {
  const { brl } = usePrivateFormat()
  const thisYear = new Date().getFullYear()
  const wallet = useSelectedWallet()
  const settings = useTaxSettings()
  const [chosenYear, setChosenYear] = useState<number | null>(null)
  const [openMonth, setOpenMonth] = useState<number | null>(null)
  const [editingBalance, setEditingBalance] = useState(false)
  const [tab, setTab] = useState<Tab>('monthly')
  const tabsId = useId()
  const year = chosenYear ?? thisYear
  const taxYear = useTaxYear(year)
  // Tax covers every wallet: these never follow the selection.
  const operations = useOperations({ all: true })
  const fixedIncome = useFixedIncome({ all: true })
  const markPaid = useMarkDarfPaid()
  const unmark = useUnmarkDarfPaid()
  const confirm = useConfirm()

  // The year query reports the first calculated month over the whole history,
  // which is set even when the opening dialog was never saved. The declaration
  // goes further back: a year with only purchases or fixed income still has
  // Bens e Direitos. Never a year after this one: it has nothing to declare.
  const firstDays = [
    taxYear.data?.start_month ?? settings.data?.start_month,
    ...(operations.data ?? []).map((o) => o.date),
    ...(fixedIncome.data ?? []).map((f) => f.start),
  ]
  const firstYear = Math.min(thisYear, ...firstDays.filter((d) => d != null).map((d) => Number(d.slice(0, 4))))
  const years = Array.from({ length: thisYear - firstYear + 1 }, (_, i) => thisYear - i)

  async function askUnmark(m: TaxMonth) {
    const ok = await confirm({
      title: 'Desmarcar pagamento?',
      message: `O DARF de ${MONTH_ABBR[monthNumber(m) - 1]}/${year} voltará a aparecer como a pagar.`,
      confirmLabel: 'Desmarcar',
    })
    if (ok) unmark.mutate({ year, month: monthNumber(m) })
  }

  const data = taxYear.data
  const months = data?.months ?? []
  const thisMonth = todayIso().slice(0, 7)
  // The fee note is the same in every month with imported trades: say it once, naming the months.
  const warnings = months.flatMap((m) => m.warnings.filter((w) => w !== 'SALES_WITHOUT_FEES').map((w) => ({ m, w })))
  const withoutFees = months.filter((m) => m.warnings.includes('SALES_WITHOUT_FEES')).map((m) => MONTH_ABBR[monthNumber(m) - 1])
  const error = markPaid.error ?? unmark.error

  return (
    <div className="page">
      {error && (
        <p className="alert error" role="alert">
          {error.message}
        </p>
      )}
      <section className="card" aria-labelledby="tax-title">
        <div className="card-head">
          <h2 id="tax-title">Imposto de Renda</h2>
          <label className="inline year-select">
            Ano
            <select value={year} onChange={(e) => setChosenYear(Number(e.target.value))}>
              {years.map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
          <button onClick={() => setEditingBalance(true)}>Prejuízos iniciais</button>
        </div>
        <p className="alert disclaimer">
          <NoticeIcon />
          <span>{TAX_DISCLAIMER}</span>
        </p>
        {wallet !== null && <p className="muted">O imposto considera todas as carteiras.</p>}
        <div role="tablist" className="tabs tax-tabs">
          {TABS.map((t) => (
            <button
              key={t.value}
              role="tab"
              id={`${tabsId}-${t.value}`}
              aria-selected={tab === t.value}
              aria-controls={`${tabsId}-panel`}
              onClick={() => setTab(t.value)}
            >
              {t.label}
            </button>
          ))}
        </div>
        {tab === 'monthly' && (
          <div role="tabpanel" id={`${tabsId}-panel`} aria-labelledby={`${tabsId}-monthly`}>
            {taxYear.isPending && <p className="muted">Carregando imposto…</p>}
            {taxYear.isError && (
              <p className="alert error" role="alert">
                {taxYear.error.message}
              </p>
            )}
            {data && (
              <p className="muted">
                Prejuízo a compensar: Comum {brl(data.comum_loss_end)} · FII {brl(data.fii_loss_end)}
              </p>
            )}
            {!data ? null : !months.some(hasActivity) ? (
              <p className="muted">Nenhuma venda em {year}.</p>
            ) : (
              <div className="table-wrap">
                <table className="data" aria-label="Imposto por mês">
                  <thead>
                    <tr>
                      <th>Mês</th>
                      <th className="num">Vendas ações</th>
                      <th className="num">Comum</th>
                      <th className="num">FII</th>
                      <th className="num">DARF</th>
                      <th>Vence</th>
                      <th>Situação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {months.map((m) => (
                      <tr key={m.month}>
                        <td>
                          <button className="link" onClick={() => setOpenMonth(monthNumber(m))}>
                            {MONTH_ABBR[monthNumber(m) - 1]}
                          </button>
                        </td>
                        <td className="num">{isZero(m.stock_sales) ? '—' : brl(m.stock_sales)}</td>
                        <td className="num">{comumCell(m, brl)}</td>
                        <td className="num">{isZero(m.fii_tax) ? '—' : brl(m.fii_tax)}</td>
                        <td className="num">{isZero(m.darf) ? '—' : brl(m.darf)}</td>
                        <td>{m.status === 'NO_TAX' || m.status === 'CARRIED' ? '—' : dayMonth(m.due_date)}</td>
                        <td>
                          <Status
                            m={m}
                            label={`${MONTH_NAMES[monthNumber(m) - 1]} de ${year}`}
                            inProgress={m.month.slice(0, 7) >= thisMonth}
                            onPay={() =>
                              markPaid.mutate({
                                year,
                                month: monthNumber(m),
                                paidOn: todayIso(),
                              })
                            }
                            onUnmark={() => askUnmark(m)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {(warnings.length > 0 || withoutFees.length > 0) && (
              <ul className="notes">
                {withoutFees.length > 0 && (
                  <li>
                    <strong>{withoutFees.join(', ')}:</strong> {FEES_NOTE}
                  </li>
                )}
                {warnings.map(({ m, w }) => (
                  <li key={`${m.month}-${w}`}>
                    <strong>{MONTH_ABBR[monthNumber(m) - 1]}:</strong> {warningText(w, m, brl)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      {tab === 'annual' && (
        <div role="tabpanel" id={`${tabsId}-panel`} aria-labelledby={`${tabsId}-annual`} className="page">
          <DeclarationTab year={year} onEditOpening={() => setEditingBalance(true)} />
        </div>
      )}

      {openMonth != null && <TaxMonthDetail year={year} month={openMonth} onClose={() => setOpenMonth(null)} />}
      {editingBalance && !settings.isPending && <OpeningBalanceDialog initial={settings.data} onClose={() => setEditingBalance(false)} />}
    </div>
  )
}

function Status({ m, label, inProgress, onPay, onUnmark }: { m: TaxMonth; label: string; inProgress: boolean; onPay: () => void; onUnmark: () => void }) {
  switch (m.status) {
    case 'NO_TAX':
      return <>—</>
    case 'CARRIED':
      return <>Acumula para o mês seguinte</>
    case 'DUE':
      // The month isn't over: sales may still change this DARF.
      if (inProgress) return <span className="muted">mês em andamento</span>
      return (
        <>
          <span>a pagar</span>{' '}
          <button onClick={onPay} aria-label={`Marcar ${label} como pago`}>
            Marcar como pago
          </button>
        </>
      )
    case 'PAID':
      return (
        <button className="link" onClick={onUnmark} aria-label={`Desmarcar ${label} como pago`} title={m.paid_on ? `Pago em ${brDate(m.paid_on)}` : undefined}>
          pago ✓
        </button>
      )
    case 'OVERDUE':
      return (
        <>
          <span>vencido</span>{' '}
          <button onClick={onPay} aria-label={`Marcar ${label} como pago`}>
            Marcar como pago
          </button>
          <br />
          <small className="muted">Gere a guia com multa e juros no Sicalc da Receita.</small>
        </>
      )
  }
}

function warningText(w: TaxMonth['warnings'][number], m: TaxMonth, brl: (v: string) => string): string {
  switch (w) {
    case 'SAME_DAY_TRADES':
      return SAME_DAY_NOTE
    case 'SALES_WITHOUT_FEES':
      return FEES_NOTE
    case 'PAID_AMOUNT_DIFFERS':
      return `Pago ${brl(m.paid_amount ?? '0')}, recalculado ${brl(m.darf)}.`
    case 'EXCLUDED_ASSETS':
      return EXCLUDED_NOTE
  }
}
