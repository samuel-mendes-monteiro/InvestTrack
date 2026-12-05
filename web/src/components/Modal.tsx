import { useEffect, useId, useRef, type ReactNode } from 'react'
import { CloseIcon } from './Icons'

/** A dialog over the page: a title bar with a close button, then the content. Esc or a click outside closes it too. */
export function Modal({
  title,
  onClose,
  children,
  className,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  className?: string
}) {
  const titleId = useId()
  const box = useRef<HTMLDivElement>(null)
  // Parents pass a new arrow function on every render. Reading it through a ref
  // lets the effect below run once, on open: if it depended on onClose, any
  // re-render of the parent (a refetch, say) would yank focus back to the
  // first field while the user is typing in another.
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    // The first field, not the close button in the title bar: you opened it to type.
    box.current?.querySelector<HTMLElement>('.modal-body :is(input, select, button)')?.focus()
    // Dialogs can stack (a confirm over a form). Every one listens on document,
    // so only the topmost, the last backdrop in the page, answers to Esc.
    const onKey = (e: KeyboardEvent) => {
      const backdrops = document.querySelectorAll('.backdrop')
      if (e.key === 'Escape' && backdrops[backdrops.length - 1] === box.current?.parentElement) close.current()
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      previous?.focus() // back to the button that opened it, for keyboard users
    }
  }, [])

  return (
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} className={className ? `modal ${className}` : 'modal'} role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <header className="modal-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="modal-close" aria-label="Fechar janela" onClick={onClose}>
            <CloseIcon />
          </button>
        </header>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}
