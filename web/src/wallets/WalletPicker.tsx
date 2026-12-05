import { useEffect, useId, useRef, useState } from 'react'
import { useWalletNames } from '../api/queries'
import { CheckIcon, ChevronDownIcon } from '../components/Icons'
import { selectWallet, useSelectedWallet } from './selection'

/**
 * The sidebar's wallet picker: a button showing the wallet you are in, opening
 * a panel with Geral, each wallet and the way into managing them.
 *
 * A disclosure, like the account menu (a button with aria-expanded and a panel
 * of plain buttons), rather than a native <select>: a select can't be styled
 * to sit in the sidebar, and "Gerenciar carteiras…" is an action, not a value.
 * The selected wallet is marked with aria-pressed.
 */
export function WalletPicker({ onManage }: { onManage: () => void }) {
  const selected = useSelectedWallet()
  const wallets = useWalletNames()
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const panelId = useId()

  // A saved id that is gone (deleted elsewhere, or another account's on this
  // browser) would ask the API for a wallet that isn't there: back to Geral.
  // Not while the list is refetching: a wallet just created is picked before
  // the cached list knows it.
  useEffect(() => {
    if (wallets.data && !wallets.isFetching && selected !== null && !wallets.data.some((w) => w.id === selected)) selectWallet(null)
  }, [wallets.data, wallets.isFetching, selected])

  useEffect(() => {
    if (!open) return
    function onPointer(e: PointerEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // While a just-created wallet isn't in the list yet, its name is unknown.
  const name = selected === null ? 'Geral' : (wallets.data?.find((w) => w.id === selected)?.name ?? '…')

  function pick(id: number | null) {
    selectWallet(id)
    setOpen(false)
  }

  const choices = [{ id: null, name: 'Geral' }, ...(wallets.data ?? [])]

  return (
    <div className="wallet-picker" ref={root}>
      <button
        ref={button}
        type="button"
        className="wallet-picker-button"
        aria-label={`Carteira: ${name}`}
        aria-expanded={open}
        aria-controls={panelId}
        title={name}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="wallet-picker-label" aria-hidden="true">
          Carteira
        </span>
        <span className="wallet-picker-name" aria-hidden="true">
          {name}
        </span>
        <ChevronDownIcon />
      </button>
      {open && (
        <div className="wallet-picker-panel" id={panelId}>
          {choices.map((w) => (
            <button key={w.id ?? 'geral'} type="button" aria-pressed={w.id === selected} onClick={() => pick(w.id)}>
              <span className="wallet-picker-choice">{w.name}</span>
              {w.id === selected && <CheckIcon />}
            </button>
          ))}
          <hr />
          <button
            type="button"
            onClick={() => {
              setOpen(false)
              onManage()
            }}
          >
            Gerenciar carteiras…
          </button>
        </div>
      )}
    </div>
  )
}
