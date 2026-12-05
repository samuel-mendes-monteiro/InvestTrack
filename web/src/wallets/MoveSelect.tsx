import { useWalletNames } from '../api/queries'

const GERAL = 'geral' // not a wallet id, and not the empty title option

/**
 * "Mover para…": Geral and every wallet, minus the bucket(s) the rows are
 * already in. Choosing one calls `onMove` and the select goes back to its title.
 */
export function MoveSelect({
  current,
  onMove,
  disabled,
  label = 'Mover para…',
}: {
  /** The buckets the rows are in; the option is left out only when they all share one. */
  current: (number | null)[]
  onMove: (walletId: number | null) => void
  disabled?: boolean
  label?: string
}) {
  const wallets = useWalletNames()
  const shared = current.length > 0 && current.every((c) => c === current[0]) ? current[0] : undefined
  return (
    <select
      aria-label={label}
      value=""
      disabled={disabled}
      onChange={(e) => e.target.value && onMove(e.target.value === GERAL ? null : Number(e.target.value))}
    >
      <option value="" disabled>
        Mover para…
      </option>
      {shared !== null && <option value={GERAL}>Geral</option>}
      {wallets.data
        ?.filter((w) => w.id !== shared)
        .map((w) => (
          <option key={w.id} value={w.id}>
            {w.name}
          </option>
        ))}
    </select>
  )
}
