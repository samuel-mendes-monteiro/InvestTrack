import { useEffect } from 'react'
import { useWallets } from '../api/queries'
import { selectWallet, useSelectedWallet } from './selection'

const MANAGE = 'manage'

/** The top bar's wallet picker: Geral, each wallet, and the way into managing them. */
export function WalletSelect({ onManage }: { onManage: () => void }) {
  const selected = useSelectedWallet()
  const wallets = useWallets()

  // A saved id that is gone (deleted elsewhere, or another account's on this
  // browser) would ask the API for a wallet that isn't there: back to Geral.
  useEffect(() => {
    if (wallets.data && selected !== null && !wallets.data.some((w) => w.id === selected)) selectWallet(null)
  }, [wallets.data, selected])

  function change(value: string) {
    if (value === MANAGE) onManage() // not a choice: the select snaps back to what it showed
    else selectWallet(value === '' ? null : Number(value))
  }

  return (
    <select
      className="wallet-select"
      aria-label="Carteira"
      value={selected === null ? '' : String(selected)}
      onChange={(e) => change(e.target.value)}
    >
      <option value="">Geral</option>
      {wallets.data?.map((w) => (
        <option key={w.id} value={w.id}>
          {w.name}
        </option>
      ))}
      <option value={MANAGE}>Gerenciar carteiras…</option>
    </select>
  )
}
