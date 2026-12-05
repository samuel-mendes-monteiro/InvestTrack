import { NavLink } from 'react-router'
import { AccountMenu } from '../auth/AccountMenu'
import { LogoMark } from '../components/Icons'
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
 * top bar and its nav into the bottom tab bar, so the picker and the account
 * button exist once in the page (and once for screen readers).
 */
export function Sidebar({ onManage, email, onLogout, leaving }: Props) {
  return (
    <aside className="sidebar">
      <strong className="brand">
        <LogoMark />
        <span className="brand-word">InvestTrack</span>
      </strong>
      <WalletPicker onManage={onManage} />
      <nav className="app-nav" aria-label="Áreas">
        {PAGES.map((p) => (
          <NavLink key={p.path} to={p.path} end>
            {p.icon}
            <span>{p.label}</span>
          </NavLink>
        ))}
      </nav>
      <span className="spacer" />
      <AccountMenu email={email} onLogout={onLogout} leaving={leaving} />
    </aside>
  )
}
