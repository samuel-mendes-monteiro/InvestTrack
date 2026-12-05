import { useEffect, useState } from 'react'
import { CheckIcon, CopyIcon } from '../components/Icons'

/**
 * Copies `text` for pasting into the Receita's program. The text is always
 * the real value, even while the privacy toggle hides it on screen: the user
 * asked for it by clicking. `label` says what is copied, for screen readers
 * (and as the tooltip). `compact` shows only the icon, for table cells.
 */
export function CopyButton({ text, label, compact = false }: { text: string; label: string; compact?: boolean }) {
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(timer)
  }, [copied])

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      // No clipboard (an old browser, a page not on https): the value is on screen to select.
    }
  }

  return (
    <button type="button" className={compact ? 'copy compact' : 'copy'} aria-label={`Copiar ${label}`} title={`Copiar ${label}`} onClick={copy}>
      {copied ? <CheckIcon /> : <CopyIcon />}
      {!compact && <span>{copied ? 'Copiado' : 'Copiar'}</span>}
    </button>
  )
}
