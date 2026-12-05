import { useLocation } from 'react-router'
import { useWalletNames } from '../api/queries'
import { EyeIcon, EyeOffIcon, PlusIcon } from '../components/Icons'
import { toggleHideValues, useHideValues } from '../privacy'
import { useSelectedWallet } from '../wallets/selection'
import { PAGES } from './pages'

/**
 * The top of every logged-in page: its title (the page's <h1>), the wallet it
 * shows, and the two actions that apply everywhere.
 *
 * Perfil, the help guide and the legal page have long titles of their own, so
 * the header leaves the title to them.
 */
export function ContentHeader({ onCreate }: { onCreate: () => void }) {
  const { pathname } = useLocation()
  const page = PAGES.find((p) => p.path === pathname)
  const selected = useSelectedWallet()
  const wallets = useWalletNames()
  const hidden = useHideValues()
  const walletName = page?.walletScoped && selected !== null ? wallets.data?.find((w) => w.id === selected)?.name : undefined

  return (
    <header className="content-header">
      {page && (
        <div className="page-title">
          <h1>{page.label}</h1>
          {walletName && <span className="muted page-wallet">· {walletName}</span>}
        </div>
      )}
      <span className="spacer" />
      {/* aria-pressed: a screen reader announces it as a toggle, on or off. */}
      <button
        className="hide-values"
        onClick={toggleHideValues}
        aria-pressed={hidden}
        aria-label="Ocultar valores"
        title={hidden ? 'Mostrar valores' : 'Ocultar valores (as porcentagens continuam)'}
      >
        {hidden ? <EyeOffIcon /> : <EyeIcon />}
      </button>
      <button className="primary new-operation" onClick={onCreate}>
        <PlusIcon />
        <span>Nova operação</span>
      </button>
    </header>
  )
}
