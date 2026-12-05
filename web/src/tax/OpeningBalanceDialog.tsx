import { useState, type FormEvent } from 'react'
import { useSetTaxSettings } from '../api/queries'
import { Modal } from '../components/Modal'
import { brDecimal, decimalField, isZero } from '../format'

type Initial = { start_month: string | null; comum_loss: string; fii_loss: string }

/** Where the calculation starts and the losses you already carried into it. */
export function OpeningBalanceDialog({ initial, onClose }: { initial: Initial | undefined; onClose: () => void }) {
  const [start, setStart] = useState(initial?.start_month?.slice(0, 7) ?? '')
  // Shown as typed ("1.234,50"), not as the API sends it ("1234.50").
  const asTyped = (loss: string | undefined) => (loss == null || isZero(loss) ? '' : brDecimal(loss))
  const [comum, setComum] = useState(asTyped(initial?.comum_loss))
  const [fii, setFii] = useState(asTyped(initial?.fii_loss))
  const [invalid, setInvalid] = useState<string | null>(null)
  const save = useSetTaxSettings()

  function submit(event: FormEvent) {
    event.preventDefault()
    try {
      if (!start) throw new Error('Informe o mês de início.')
      save.mutate(
        {
          start_month: `${start}-01`,
          comum_loss: decimalField('Prejuízo Comum', comum, '0'),
          fii_loss: decimalField('Prejuízo FII', fii, '0'),
        },
        { onSuccess: onClose },
      )
      setInvalid(null)
    } catch (e) {
      setInvalid((e as Error).message)
    }
  }

  const error = invalid ?? (save.isError ? save.error.message : null)

  return (
    <Modal title="Prejuízos iniciais" onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <p className="muted">
          Comum: ações, units, ETFs e BDRs. O imposto é calculado a partir do mês de início. Se você já tinha prejuízo acumulado a compensar, informe aqui
          (veja na sua última declaração ou no controle da corretora).
        </p>
        <div className="grid2">
          <label>
            Mês de início
            <input type="month" required value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
          <span />
          <label>
            Prejuízo Comum (R$)
            <input inputMode="decimal" value={comum} onChange={(e) => setComum(e.target.value)} placeholder="0,00" />
          </label>
          <label>
            Prejuízo FII (R$)
            <input inputMode="decimal" value={fii} onChange={(e) => setFii(e.target.value)} placeholder="0,00" />
          </label>
        </div>
        {error && (
          <p className="alert error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button type="button" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" className="primary" disabled={save.isPending}>
            Salvar
          </button>
        </div>
      </form>
    </Modal>
  )
}
