import { useEffect, useId, useRef, useState } from 'react'
import { NavLink } from 'react-router'

type Props = {
  /** Undefined while /auth/me loads: the menu still opens, so Sair is always reachable. */
  email?: string
  onLogout: () => void
  leaving: boolean
}

/**
 * The account button in the bar: just the avatar, opening a small panel with
 * the e-mail, Perfil and Sair.
 *
 * A disclosure (a button with aria-expanded that shows a panel), not an ARIA
 * menu: role="menu" promises arrow-key navigation, and with two items Tab
 * already does the job. Escape and a click outside close it, as people expect
 * from any dropdown.
 */
export function AccountMenu({ email, onLogout, leaving }: Props) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const panelId = useId()

  useEffect(() => {
    if (!open) return
    function onPointer(e: PointerEvent) {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      setOpen(false)
      button.current?.focus() // focus goes back where it came from, not to the page's top
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div className="account-menu" ref={root}>
      <button
        ref={button}
        type="button"
        className="profile-button"
        aria-label={email ? `Conta de ${email}` : 'Conta'}
        aria-expanded={open}
        aria-controls={panelId}
        title={email}
        data-email={email}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="avatar" aria-hidden="true">
          {email ? email[0].toUpperCase() : '?'}
        </span>
      </button>
      {open && (
        <div className="account-panel" id={panelId}>
          {email && <p className="account-email">{email}</p>}
          <NavLink to="/perfil" onClick={() => setOpen(false)}>
            Perfil
          </NavLink>
          <button type="button" className="logout" onClick={onLogout} disabled={leaving}>
            Sair
          </button>
        </div>
      )}
    </div>
  )
}
