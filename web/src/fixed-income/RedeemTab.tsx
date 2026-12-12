import { useState } from 'react'
import { useFixedIncome } from '../api/queries'
import { brDate } from '../format'
import { usePrivateFormat } from '../privacy'
import { rateLabel } from './rate'
import { RedemptionForm } from './RedemptionForm'

/** "Nova operação" → Renda fixa → Resgate: pick a running investment, then redeem it. */
export function RedeemTab({ onClose }: { onClose: () => void }) {
  const { brl } = usePrivateFormat()
  const investments = useFixedIncome()
  const [chosen, setChosen] = useState<number | null>(null)

  if (investments.isPending) return <p className="muted">Carregando suas aplicações…</p>
  if (investments.isError) return <p className="alert error">{investments.error.message}</p>
  const running = investments.data.filter((f) => f.status === 'ACTIVE')
  const investment = running.find((f) => f.id === chosen) ?? running[0]
  if (!investment) {
    return <p className="muted">Nenhuma aplicação de renda fixa para resgatar. Registre uma na aba Aplicação.</p>
  }

  return (
    <div className="stack">
      <label>
        Aplicação
        <select value={investment.id} onChange={(e) => setChosen(Number(e.target.value))}>
          {running.map((f) => (
            <option key={f.id} value={f.id}>
              {`${f.name} · ${rateLabel(f)}`}
            </option>
          ))}
        </select>
      </label>
      <section className="available" aria-label="Disponível para resgate">
        <dl>
          <div>
            <dt>Disponível (bruto)</dt>
            <dd>{brl(investment.gross)}</dd>
          </div>
          <div>
            <dt>Líquido, após IR e IOF</dt>
            <dd>{brl(investment.net)}</dd>
          </div>
        </dl>
        {investment.as_of && (
          <small className="muted">Em {brDate(investment.as_of)}, último dia com CDI publicado.</small>
        )}
      </section>
      {/* Keyed: another investment starts a clean form. */}
      <RedemptionForm key={investment.id} investment={investment} onDone={onClose} onCancel={onClose} />
    </div>
  )
}
