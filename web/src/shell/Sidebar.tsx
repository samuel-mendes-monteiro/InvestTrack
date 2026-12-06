import { useEffect, useRef, useState } from 'react'
import { NavLink } from 'react-router'
import { AccountMenu } from '../auth/AccountMenu'
import { CloseIcon, LogoMark, MenuIcon } from '../components/Icons'
import { WalletPicker } from '../wallets/WalletPicker'
import { PAGES } from './pages'

type Props = {
  onManage: () => void
  email?: string
  onLogout: () => void
  leaving: boolean
}

/**
 * The app's navigation: logo, the wallet you are in, the areas and the account.
 *
 * One element for every screen size: below 900px CSS turns it into the phone's
 * top bar and its nav into a drawer that slides in from the right, opened by
 * the menu button. The picker and the account button exist once in the page
 * (and once for screen readers).
 */
export function Sidebar({ onManage, email, onLogout, leaving }: Props) {
  const [open, setOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)

  // While the drawer is open: focus goes into it, and Escape closes it and
  // hands focus back to the button that opened it, so a keyboard user is never
  // left on an element that just disappeared.
  useEffect(() => {
    if (!open) return
    closeButton.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        menuButton.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <aside className="sidebar">
      <strong className="brand">
        <LogoMark />
        <span className="brand-word">InvestTrack</span>
      </strong>
      <WalletPicker onManage={onManage} />
      <nav id="app-nav" className={open ? 'app-nav open' : 'app-nav'} aria-label="Áreas">
        <button ref={closeButton} className="icon-button nav-close" onClick={() => setOpen(false)} aria-label="Fechar menu">
          <CloseIcon />
        </button>
        {PAGES.map((p) => (
          <NavLink key={p.path} to={p.path} end onClick={() => setOpen(false)}>
            {p.icon}
            <span>{p.label}</span>
          </NavLink>
        ))}
      </nav>
      {/* Tapping anywhere outside the drawer closes it. Mouse/touch only: the
          keyboard has Escape and the close button. */}
      {open && <div className="nav-scrim" onClick={() => setOpen(false)} />}
      <span className="spacer" />
      <AccountMenu email={email} onLogout={onLogout} leaving={leaving} />
      <button
        ref={menuButton}
        className="icon-button nav-toggle"
        onClick={() => setOpen(true)}
        aria-expanded={open}
        aria-controls="app-nav"
        aria-label="Abrir menu"
      >
        <MenuIcon />
      </button>
    </aside>
  )
}
