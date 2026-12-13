import { useState } from 'react'
import type { Wallet } from '../api/queries'
import { wholePct } from '../format'
import { usePrivateFormat } from '../privacy'
import { ManageWalletsDialog } from './ManageWalletsDialog'
import { barPercent, deadlineText } from './progress'

/**
 * A wallet's goal in facts: how much it has, how much is left, and the
 * deadline. Nothing is judged beyond the two tags: whether it reached the goal
 * and whether the month has passed.
 */
export function GoalProgress({ wallet }: { wallet: Wallet }) {
  const { brl } = usePrivateFormat()
  if (wallet.goal_amount == null) {
    // No goal to measure against: just what it is worth, when known.
    return <span className="muted goal-line">{wallet.current == null ? 'sem meta' : `${brl(wallet.current)} · sem meta`}</span>
  }

  const deadline = deadlineText(wallet)
  return (
    <span className="goal">
      <span className="goal-head">
        <strong className="goal-percent">{wallet.progress == null ? '—' : wholePct(wallet.progress)}</strong>
        {wallet.reached && <span className="chip positive">Meta atingida</span>}
        {wallet.past_deadline && <span className="chip negative">Prazo vencido</span>}
      </span>
      <span
        className="progress goal-bar"
        role="progressbar"
        aria-label={`Progresso de ${wallet.name}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={wallet.progress == null ? undefined : barPercent(wallet.progress)}
      >
        <span className="progress-fill" style={{ transform: `scaleX(${barPercent(wallet.progress) / 100})` }} />
      </span>
      <span className="goal-line">
        {wallet.current == null ? (
          <span className="muted">atualizando… (aguardando as cotações)</span>
        ) : (
          <>
            {brl(wallet.current)} de {brl(wallet.goal_amount)}
            {!wallet.reached && wallet.left != null && ` · faltam ${brl(wallet.left)}`}
          </>
        )}
      </span>
      {deadline && <span className="muted goal-line">{deadline}</span>}
    </span>
  )
}

/** The selected wallet's goal, above its pages; without one, the way to set it. */
export function GoalCard({ wallet }: { wallet: Wallet }) {
  const [editing, setEditing] = useState(false)
  const hasGoal = wallet.goal_amount != null

  return (
    <section className="card goal-card" aria-label={`Meta de ${wallet.name}`}>
      <div className="card-head">
        <h2>{hasGoal ? `Meta de ${wallet.name}` : wallet.name}</h2>
        <button className={hasGoal ? 'link' : undefined} onClick={() => setEditing(true)}>
          {hasGoal ? 'Editar meta' : 'Definir meta'}
        </button>
      </div>
      <GoalProgress wallet={wallet} />
      {editing && <ManageWalletsDialog initialId={wallet.id} onClose={() => setEditing(false)} />}
    </section>
  )
}
