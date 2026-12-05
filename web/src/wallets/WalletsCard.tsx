import { useState } from 'react'
import { useWallets } from '../api/queries'
import { GoalProgress } from './GoalCard'
import { ManageWalletsDialog } from './ManageWalletsDialog'
import { selectWallet } from './selection'

/** Geral's view of the goal wallets: each one's progress, a click away from opening it. */
export function WalletsCard() {
  const wallets = useWallets()
  const [managing, setManaging] = useState(false)

  // Wallets are an extra: while they load, or if they fail, the page stands without them.
  if (!wallets.data) return null

  return (
    <section className="card wallets-card" aria-labelledby="wallets-title">
      <div className="card-head">
        <h2 id="wallets-title">Carteiras</h2>
        <button className="link" onClick={() => setManaging(true)}>
          Gerenciar
        </button>
      </div>
      {wallets.data.length === 0 ? (
        <div className="wallets-empty">
          <p className="muted">Separe seus investimentos por objetivo, cada um com sua meta e prazo.</p>
          <button onClick={() => setManaging(true)}>Criar carteira</button>
        </div>
      ) : (
        <ul className="wallet-list">
          {wallets.data.map((w) => (
            <li key={w.id}>
              <button className="wallet-row" onClick={() => selectWallet(w.id)}>
                <span className="wallet-name">{w.name}</span>
                <GoalProgress wallet={w} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {managing && <ManageWalletsDialog onClose={() => setManaging(false)} />}
    </section>
  )
}
