import { useState } from 'react'
import { Modal } from '../components/Modal'
import { FixedIncomeForm } from '../fixed-income/FixedIncomeForm'
import { RedeemTab } from '../fixed-income/RedeemTab'
import { OperationFields } from './OperationForm'
import { TreasuryForm } from '../treasury/TreasuryForm'
import { TreasurySaleForm } from '../treasury/TreasurySaleForm'

export type Kind = 'stock' | 'fixed-income' | 'treasury'

const KINDS: { value: Kind; label: string }[] = [
  { value: 'stock', label: 'Bolsa' }, // ações, FIIs, ETFs e BDRs
  { value: 'fixed-income', label: 'Renda fixa' },
  { value: 'treasury', label: 'Tesouro Direto' },
]

/**
 * The "Nova operação" button's dialog: a trade on the exchange, a fixed
 * income investment or a Tesouro Direto purchase. One frame for all, so
 * switching doesn't close and reopen the dialog (focus and scroll stay put).
 */
export function NewOperationDialog({
  onClose,
  initialKind = 'stock',
}: {
  onClose: () => void
  /** Which side opens first; the user can still switch. */
  initialKind?: Kind
}) {
  const [kind, setKind] = useState<Kind>(initialKind)

  return (
    <Modal title="Nova operação" onClose={onClose}>
      <div className="kind-switch" role="group" aria-label="O que registrar">
        {KINDS.map((k) => (
          <button key={k.value} type="button" aria-pressed={kind === k.value} onClick={() => setKind(k.value)}>
            {k.label}
          </button>
        ))}
      </div>
      {kind === 'stock' && <OperationFields onClose={onClose} />}
      {kind === 'fixed-income' && <FixedIncomeTab onClose={onClose} />}
      {kind === 'treasury' && <TreasuryTab onClose={onClose} />}
    </Modal>
  )
}

/** Fixed income: a new investment, or redeeming one already running. */
function FixedIncomeTab({ onClose }: { onClose: () => void }) {
  const [side, setSide] = useState<'apply' | 'redeem'>('apply')
  return (
    <>
      <div className="kind-switch" role="group" aria-label="Aplicação ou resgate">
        <button type="button" aria-pressed={side === 'apply'} onClick={() => setSide('apply')}>
          Aplicação
        </button>
        <button type="button" aria-pressed={side === 'redeem'} onClick={() => setSide('redeem')}>
          Resgate
        </button>
      </div>
      {side === 'apply' ? <FixedIncomeForm onClose={onClose} /> : <RedeemTab onClose={onClose} />}
    </>
  )
}

/** Tesouro Direto: buying a title, or selling units of a purchase back (an early redemption). */
function TreasuryTab({ onClose }: { onClose: () => void }) {
  const [side, setSide] = useState<'buy' | 'sell'>('buy')
  return (
    <>
      <div className="kind-switch" role="group" aria-label="Compra ou venda">
        <button type="button" aria-pressed={side === 'buy'} onClick={() => setSide('buy')}>
          Compra
        </button>
        <button type="button" aria-pressed={side === 'sell'} onClick={() => setSide('sell')}>
          Venda (resgate)
        </button>
      </div>
      {side === 'buy' ? <TreasuryForm onClose={onClose} /> : <TreasurySaleForm onClose={onClose} />}
    </>
  )
}
