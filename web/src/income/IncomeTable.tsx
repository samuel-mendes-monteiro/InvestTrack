import type { Income } from '../api/queries'
import { brDate, perShare, sumDecimals } from '../format'
import { usePrivateFormat } from '../privacy'
import { INCOME_TYPES } from '../labels'
import { MoveSelect } from '../wallets/MoveSelect'

const MONTH_NAMES = [
  'Janeiro',
  'Fevereiro',
  'Março',
  'Abril',
  'Maio',
  'Junho',
  'Julho',
  'Agosto',
  'Setembro',
  'Outubro',
  'Novembro',
  'Dezembro',
]

/**
 * Income items, in the order given. `byMonth` splits them under a heading per
 * payment month, with that month's net total. `onDelete` adds the manual
 * items' actions (B3's are computed from the trades and can't be changed).
 */
export function IncomeTable({
  label,
  items,
  byMonth,
  onDelete,
  onMove,
  deleting,
}: {
  label: string
  items: Income[]
  byMonth?: boolean
  onDelete?: (income: Income) => void
  /** A move select on the manual items; computed (B3) ones have no bucket of their own. */
  onMove?: (income: Income, walletId: number | null) => void
  deleting?: boolean
}) {
  const { brl, quantity } = usePrivateFormat()

  // Consecutive items of the same month form a group; one group when not by month.
  const groups: { month: string; items: Income[] }[] = []
  for (const i of items) {
    const month = byMonth ? i.date.slice(0, 7) : ''
    const last = groups.at(-1)
    if (last && last.month === month) last.items.push(i)
    else groups.push({ month, items: [i] })
  }

  return (
    <div className="table-wrap">
      <table className="data income-table" aria-label={label}>
        <thead>
          <tr>
            <th>Pagamento</th>
            <th>Ativo</th>
            <th>Data com</th>
            <th className="num">Qtd</th>
            <th className="num">Por ação</th>
            <th className="num">Bruto</th>
            <th className="num">IR</th>
            <th className="num">Líquido</th>
            {onDelete && (
              <th>
                <span className="sr-only">Ações</span>
              </th>
            )}
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g.month || 'all'}>
            {g.month && (
              <tr className="month-row">
                <th colSpan={7} scope="colgroup">
                  <span className="month-name">
                    {MONTH_NAMES[Number(g.month.slice(5)) - 1]} de {g.month.slice(0, 4)}
                  </span>
                </th>
                {/* The month's net total, under Líquido. */}
                <td className="num month-total">{brl(sumDecimals(g.items.map((i) => i.net)))}</td>
                {onDelete && <td />}
              </tr>
            )}
            {g.items.map((i, n) => {
              const manual = i.source === 'MANUAL' && i.id != null
              return (
                // B3 items have no id (computed, not stored), so the key needs more.
                <tr key={i.id ?? `${i.ticker}-${i.income_type}-${i.date}-${n}`}>
                  <td>{brDate(i.date)}</td>
                  <td className="income-asset">
                    <strong>{i.ticker}</strong>
                    {i.source === 'MANUAL' && <span className="chip">Manual</span>}
                    <span className="income-type">{INCOME_TYPES[i.income_type]}</span>
                  </td>
                  <td className="muted">{i.record_date ? brDate(i.record_date) : '—'}</td>
                  <td className="num">{i.quantity == null ? '—' : quantity(i.quantity)}</td>
                  <td className="num muted">{perShare(i.rate)}</td>
                  <td className="num">{brl(i.amount)}</td>
                  <td className="num muted">{brl(i.tax)}</td>
                  <td className="num income-net">{brl(i.net)}</td>
                  {onDelete && (
                    <td>
                      {manual && (
                        <div className="row-actions">
                          {onMove && (
                            <MoveSelect
                              label={`Mover provento #${i.id} para…`}
                              current={[i.wallet_id]}
                              disabled={deleting}
                              onMove={(walletId) => onMove(i, walletId)}
                            />
                          )}
                          <button
                            className="danger"
                            onClick={() => onDelete(i)}
                            disabled={deleting}
                            aria-label={`Apagar provento #${i.id}`}
                          >
                            Apagar
                          </button>
                        </div>
                      )}
                    </td>
                  )}
                </tr>
              )
            })}
          </tbody>
        ))}
      </table>
    </div>
  )
}
