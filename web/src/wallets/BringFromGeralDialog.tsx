import { useState } from 'react'
import { Link } from 'react-router'
import { useFixedIncome, useMoveFixedIncome, useMoveOperations, useOperations } from '../api/queries'
import { Modal } from '../components/Modal'
import { usePrivateFormat } from '../privacy'
import { geralItems } from './geralItems'
import { selectWallet } from './selection'

/**
 * Fill a new wallet from Geral: pick whole assets (every trade of a ticker,
 * or an investment) and move them in one go. Splitting a ticker between
 * wallets is done trade by trade in Operações.
 */
export function BringFromGeralDialog({
  walletId,
  walletName,
  onClose,
}: {
  walletId: number
  walletName: string
  onClose: () => void
}) {
  const { brl } = usePrivateFormat()
  const operations = useOperations({ all: true })
  const fixedIncome = useFixedIncome({ all: true })
  const moveOps = useMoveOperations()
  const moveFi = useMoveFixedIncome()
  const [checked, setChecked] = useState<string[]>([])
  const [failed, setFailed] = useState<string | null>(null)

  const items = geralItems(operations.data ?? [], fixedIncome.data ?? [], brl)
  const chosen = items.filter((i) => checked.includes(i.key))
  const moving = moveOps.isPending || moveFi.isPending

  /** Trades in one request (all or none); each investment has its own. */
  function move() {
    setFailed(null)
    const ids = chosen.flatMap((i) => i.opIds).sort((a, b) => a - b)
    Promise.all([
      ids.length ? moveOps.mutateAsync({ ids, walletId }) : null,
      ...chosen.flatMap((i) => (i.fiId == null ? [] : [moveFi.mutateAsync({ id: i.fiId, walletId })])),
    ]).then(onClose, (e: Error) => setFailed(e.message))
  }

  return (
    <Modal title={`Trazer da Geral para ${walletName}`} onClose={onClose}>
      <div className="stack">
        <p className="muted">
          Marque os ativos desta carteira. Cada ativo vem inteiro: todas as operações do ticker, com os proventos
          lançados à mão.
        </p>
        {(operations.isPending || fixedIncome.isPending) && <p className="muted">Carregando…</p>}
        {failed && (
          <p className="alert error" role="alert">
            Não foi possível mover: {failed}
          </p>
        )}
        {items.length > 0 && (
          <ul className="pick-list" aria-label="Ativos na Geral">
            {items.map((i) => (
              <li key={i.key}>
                <label>
                  <input
                    type="checkbox"
                    checked={checked.includes(i.key)}
                    onChange={(e) => setChecked((c) => (e.target.checked ? [...c, i.key] : c.filter((k) => k !== i.key)))}
                  />
                  <strong>{i.name}</strong>
                  {i.tag && <span className="muted small-tag">{i.tag}</span>}
                  <span className="muted pick-detail">{i.detail}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        <p className="muted small">
          Quer dividir um ativo entre carteiras?{' '}
          <Link
            to="/operacoes"
            onClick={() => {
              selectWallet(null) // Operações under Geral lists every trade
              onClose()
            }}
          >
            Mova operação por operação em Operações
          </Link>
          .
        </p>
        <div className="actions">
          <button onClick={onClose}>Cancelar</button>
          <button className="primary" disabled={!chosen.length || moving} onClick={move}>
            {moving
              ? 'Movendo…'
              : chosen.length
                ? `Mover ${chosen.length} ${chosen.length === 1 ? 'ativo' : 'ativos'}`
                : 'Mover'}
          </button>
        </div>
      </div>
    </Modal>
  )
}
