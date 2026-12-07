import { useId, useState, type KeyboardEvent } from 'react'

const MAX_SHOWN = 8

/** Tickers containing the query, the ones starting with it first. */
function matching(tickers: string[], query: string): string[] {
  if (!query) return []
  const starts = tickers.filter((t) => t.startsWith(query) && t !== query)
  const contains = tickers.filter((t) => !t.startsWith(query) && t.includes(query))
  return [...starts, ...contains].slice(0, MAX_SHOWN)
}

/**
 * A text field with B3's tickers listed under it as the user types (the
 * WAI-ARIA combobox pattern). Typing stays free: a ticker not in the list,
 * or one typed before the list arrives, is just as valid.
 */
export function TickerInput({
  value,
  onChange,
  tickers,
  placeholder,
}: {
  value: string
  onChange: (value: string) => void
  tickers: string[]
  placeholder?: string
}) {
  const listId = useId()
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const options = matching(tickers, value.trim().toUpperCase())
  const shown = open && options.length > 0
  const current = Math.min(active, options.length - 1)

  function pick(ticker: string) {
    onChange(ticker)
    setOpen(false)
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!shown) return setOpen(true)
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((current + step + options.length) % options.length)
    } else if (e.key === 'Enter' && shown) {
      e.preventDefault() // picks the ticker instead of submitting the form
      pick(options[current])
    } else if (e.key === 'Escape' && shown) {
      e.stopPropagation() // closes the list, not the dialog around it
      setOpen(false)
    }
  }

  return (
    <div className="combobox">
      <input
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={shown}
        aria-controls={listId}
        aria-activedescendant={shown ? `${listId}-${current}` : undefined}
        value={value}
        onChange={(e) => {
          onChange(e.target.value)
          setActive(0)
          setOpen(true)
        }}
        onKeyDown={onKeyDown}
        onBlur={() => setOpen(false)}
        placeholder={placeholder}
        autoCapitalize="characters"
        autoComplete="off"
        spellCheck={false}
      />
      {shown && (
        <ul id={listId} role="listbox" className="combobox-list">
          {options.map((t, i) => (
            <li
              key={t}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === current}
              // mousedown, not click: the field keeps its focus until the pick
              onMouseDown={(e) => {
                e.preventDefault()
                pick(t)
              }}
              onMouseEnter={() => setActive(i)}
            >
              {t}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
