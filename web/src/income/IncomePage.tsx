import { useState } from 'react'
import {
  useDeleteIncome,
  useMoveIncome,
  useIncomes,
  useMonthlyIncome,
  useOperations,
  type Income,
} from '../api/queries'
import { useConfirm } from '../components/useConfirm'
import { Metric } from '../components/Metric'
import { brDate, divideDecimal, sumDecimals } from '../format'
import { usePrivateFormat } from '../privacy'
import { INCOME_TYPES } from '../labels'
import { IncomeForm } from './IncomeForm'
import { IncomeTable } from './IncomeTable'
import { MonthlyChart } from './MonthlyChart'

export function IncomePage() {
  const { brl } = usePrivateFormat()
  const incomes = useIncomes()
  const operations = useOperations()
  const remove = useDeleteIncome()
  const move = useMoveIncome()
  const confirm = useConfirm()
  const [chosenYear, setChosenYear] = useState<number | null>(null)
  const [adding, setAdding] = useState(false)

  const all = incomes.data ?? []
  const received = all.filter((i) => !i.pending)
  const pending = all.filter((i) => i.pending)
  const years = [...new Set(received.map((i) => Number(i.date.slice(0, 4))))].sort((a, b) => b - a)
  const year = chosenYear ?? years[0] ?? null // newest year until the user picks one
  const months = useMonthlyIncome(year) // hooks run on every render, so before any early return

  if (incomes.isPending) return <p className="muted">Carregando proventos…</p>
  if (incomes.isError) return <p className="alert error">{incomes.error.message}</p>

  const shown = received.filter((i) => year != null && i.date.startsWith(String(year)))
  // Summed from the full-precision items, not from the monthly totals: those
  // are already rounded, and adding rounded values drifts by cents.
  const total = sumDecimals(shown.map((i) => i.net))
  const pendingTotal = sumDecimals(pending.map((i) => i.net))
  const monthCount = months.data?.length ?? 0
  const tickers = [...new Set((operations.data ?? []).map((o) => o.ticker))].sort()

  async function confirmDelete(i: Income) {
    const what = `${INCOME_TYPES[i.income_type]} de ${i.ticker} em ${brDate(i.date)}, ${brl(i.net)} líquido`
    if (i.id == null) return
    const id = i.id
    if (
      await confirm({
        title: 'Apagar provento?',
        message: `${what}. Isso não pode ser desfeito.`,
      })
    )
      remove.mutate(id)
  }

  // Newest first: the list is read from the latest payment back.
  const shownNewestFirst = [...shown].sort((a, b) => b.date.localeCompare(a.date))
  const pendingCount = `${pending.length} ${pending.length === 1 ? 'pagamento' : 'pagamentos'}`

  return (
    <div className="page income">
      {move.isError && (
        <p className="alert error" role="alert">
          Não foi possível mover: {move.error.message}
        </p>
      )}
      {remove.isError && (
        <p className="alert error" role="alert">
          Não foi possível apagar: {remove.error.message}
        </p>
      )}

      {/* The year's figures in one band, like the Carteira's: the total big, the rest under it. */}
      <div className="portfolio-figures">
        <div className="income-hero">
          {received.length ? (
            <Metric
              hero
              label={`Recebido em ${year}`}
              value={brl(total)}
              detail="Líquido, já descontado o IR retido na fonte."
            />
          ) : (
            <p className="muted">Nenhum provento recebido ainda.</p>
          )}
          {years.length > 0 && (
            <label className="inline year-select">
              Ano
              <select value={year ?? ''} onChange={(e) => setChosenYear(Number(e.target.value))}>
                {years.map((y) => (
                  <option key={y}>{y}</option>
                ))}
              </select>
            </label>
          )}
        </div>
        {received.length > 0 && (
          <div className="metrics">
            <Metric label="IR retido no ano" value={brl(sumDecimals(shown.map((i) => i.tax)))} />
            <Metric
              label="Média por mês com provento"
              value={monthCount ? brl(divideDecimal(total, monthCount)) : '—'}
            />
            <Metric
              label="A receber"
              value={brl(pendingTotal)}
              detail={pending.length > 0 && pendingCount}
              help="Proventos já anunciados pela B3 que ainda não foram pagos."
            />
          </div>
        )}
      </div>

      {months.data && months.data.length > 0 && (
        <section className="card chart-card" aria-labelledby="monthly-title">
          <h2 id="monthly-title">Por mês</h2>
          <MonthlyChart months={months.data} />
        </section>
      )}

      {pending.length > 0 && (
        <section className="card income-list" aria-labelledby="pending-title">
          <div className="card-head">
            <h2 id="pending-title">A receber</h2>
            <span className="muted">
              {brl(pendingTotal)} · {pendingCount}
            </span>
          </div>
          <IncomeTable label="A receber" items={pending} />
        </section>
      )}

      <section className="card income-list" aria-labelledby="received-title">
        <div className="card-head">
          <h2 id="received-title">{year == null ? 'Recebidos' : `Recebidos em ${year}`}</h2>
          <button className="link" onClick={() => setAdding(true)} disabled={!tickers.length}>
            Registrar provento manual
          </button>
        </div>
        {shown.length > 0 ? (
          <IncomeTable
            label="Recebidos"
            items={shownNewestFirst}
            byMonth
            onDelete={confirmDelete}
            onMove={(i, walletId) => move.mutate({ id: i.id!, walletId })}
            deleting={remove.isPending || move.isPending}
          />
        ) : (
          <p className="muted">Nada recebido nesse período.</p>
        )}
      </section>

      <p className="chart-note">
        Proventos de ações, FIIs e ETFs são calculados sozinhos: eventos publicados pela B3 × ações que você tinha no
        fim da data com. No JCP, desconta 15% de IR retido. Registre à mão só o que a B3 não publica, como BDRs.
      </p>

      {adding && <IncomeForm tickers={tickers} onClose={() => setAdding(false)} />}
    </div>
  )
}
