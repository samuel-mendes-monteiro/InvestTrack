import { useState, type FormEvent } from 'react'
import { useCreateTreasury, useTreasuryTitles, type Schemas, type TreasuryInput } from '../api/queries'
import { decimalField, quantity, todayIso } from '../format'
import { WalletLine } from '../wallets/WalletLine'

type Title = Schemas['TreasuryTitleOut']

const keyOf = (t: Pick<Title, 'kind' | 'maturity'>) => `${t.kind}|${t.maturity}`

/** The Tesouro's rate as its site shows it: "IPCA + 7,46% a.a.", "13,65% a.a.". */
function rateText(t: Title): string | null {
  if (t.rate_buy == null) return null
  const rate = quantity(t.rate_buy)
  if (t.kind === 'SELIC') return `Selic + ${rate}% a.a.`
  if (t.kind === 'PREFIXADO' || t.kind === 'PREFIXADO_JS') return `${rate}% a.a.`
  return `IPCA + ${rate}% a.a.`
}

// Shown as typed in Brazil ("2624,47"), not as the API sends it ("2624.47").
const asTyped = (value: string) => quantity(value).replace(/\./g, '')

/**
 * A Tesouro Direto purchase, inside NewOperationDialog. The titles come from
 * the Tesouro's own prices for the purchase day, and picking one fills in
 * that day's price (editable: the user may have paid a little more or less).
 */
export function TreasuryForm({ onClose }: { onClose: () => void }) {
  const today = todayIso()
  const [start, setStart] = useState(today)
  const [chosen, setChosen] = useState<string | null>(null)
  const [count, setCount] = useState('')
  const [price, setPrice] = useState<string | null>(null) // null: the title's price, untouched
  const [invalid, setInvalid] = useState<string | null>(null)
  const titles = useTreasuryTitles(start)
  const create = useCreateTreasury()

  const list = titles.data ?? []
  const title = list.find((t) => keyOf(t) === chosen) ?? list[0]
  const shownPrice = price ?? (title ? asTyped(title.pu_buy) : '')

  function pick(key: string) {
    setChosen(key)
    setPrice(null) // a new title brings its own price
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    let body: TreasuryInput
    try {
      if (!title) throw new Error('Escolha o título.')
      body = {
        kind: title.kind,
        maturity: title.maturity,
        start,
        quantity: decimalField('Quantidade', count),
        unit_price: decimalField('Preço unitário', shownPrice),
      }
    } catch (e) {
      setInvalid((e as Error).message)
      return
    }
    setInvalid(null)
    create.mutate(body, { onSuccess: onClose })
  }

  const error = invalid ?? create.error?.message ?? null

  return (
    <form onSubmit={submit} className="stack">
      <WalletLine />
      <div className="grid2">
        <label>
          Data da compra
          <input type="date" required max={today} value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label>
          Título
          <select value={title ? keyOf(title) : ''} onChange={(e) => pick(e.target.value)} disabled={!list.length}>
            {list.map((t) => (
              <option key={keyOf(t)} value={keyOf(t)}>
                {t.label}
              </option>
            ))}
          </select>
          {title && rateText(title) && <small>Taxa do dia: {rateText(title)}</small>}
        </label>
        <label>
          Quantidade
          <input inputMode="decimal" value={count} onChange={(e) => setCount(e.target.value)} placeholder="1,5" />
          <small>Em centésimos de título, como no Tesouro.</small>
        </label>
        <label>
          Preço unitário (R$)
          <input inputMode="decimal" value={shownPrice} onChange={(e) => setPrice(e.target.value)} />
        </label>
      </div>
      {titles.isSuccess && !list.length && (
        <p className="alert warning">Aguardando os preços do Tesouro. A lista aparece sozinha em instantes.</p>
      )}
      {titles.isError && <p className="alert error">{titles.error.message}</p>}
      {error && (
        <p className="alert error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="button" onClick={onClose}>
          Cancelar
        </button>
        <button type="submit" className="primary" disabled={create.isPending}>
          Registrar
        </button>
      </div>
    </form>
  )
}
