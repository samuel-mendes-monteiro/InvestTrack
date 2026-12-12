import { useState, type FormEvent } from 'react'
import {
  useCreateTreasury,
  useTreasuryTitles,
  useUpdateTreasury,
  type Schemas,
  type TreasuryInput,
  type TreasuryPurchase,
} from '../api/queries'
import { brDate, decimalField, quantity, todayIso } from '../format'
import { WalletLine } from '../wallets/WalletLine'
import { rateText } from './rate'

type Title = Schemas['TreasuryTitleOut']

const keyOf = (t: Pick<Title, 'kind' | 'maturity'>) => `${t.kind}|${t.maturity}`

const titleRate = (t: Title) => rateText(t.kind, t.rate_buy)

// Shown as typed in Brazil ("2624,47"), not as the API sends it ("2624.47").
const asTyped = (value: string) => quantity(value).replace(/\./g, '')

/**
 * A Tesouro Direto purchase, inside NewOperationDialog. The titles come from
 * the Tesouro's own prices for the purchase day, and picking one fills in
 * that day's price (editable: the user may have paid a little more or less).
 * With `purchase`, it edits that purchase: it starts from what was paid, and
 * its wallet and sales stay.
 */
export function TreasuryForm({ onClose, purchase }: { onClose: () => void; purchase?: TreasuryPurchase }) {
  const today = todayIso()
  const [start, setStart] = useState(purchase?.start ?? today)
  const [chosen, setChosen] = useState<string | null>(purchase ? keyOf(purchase) : null)
  const [count, setCount] = useState(purchase ? asTyped(purchase.quantity) : '')
  // null: the title's price, untouched. Editing keeps the price paid.
  const [price, setPrice] = useState<string | null>(purchase ? asTyped(purchase.unit_price) : null)
  const [invalid, setInvalid] = useState<string | null>(null)
  const titles = useTreasuryTitles(start)
  const create = useCreateTreasury()
  const update = useUpdateTreasury()
  const saving = purchase ? update : create

  // The purchase's own title stays a choice even on a day it wasn't on sale.
  const own: Title | null = purchase
    ? { kind: purchase.kind, maturity: purchase.maturity, label: purchase.label, pu_buy: purchase.unit_price, rate_buy: purchase.rate }
    : null
  const fetched = titles.data ?? []
  const list = own && !fetched.some((t) => keyOf(t) === keyOf(own)) ? [own, ...fetched] : fetched
  const title = list.find((t) => keyOf(t) === chosen) ?? list[0]
  // Only a title the Tesouro sold on that day can be bought on it.
  const onSale = title != null && fetched.some((t) => keyOf(t) === keyOf(title))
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
      if (!onSale) throw new Error(`O ${title.label} não estava à venda em ${brDate(start)}.`)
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
    if (purchase) update.mutate({ id: purchase.id, body }, { onSuccess: onClose })
    else create.mutate(body, { onSuccess: onClose })
  }

  const error = invalid ?? saving.error?.message ?? null

  return (
    <form onSubmit={submit} className="stack">
      {!purchase && <WalletLine />}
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
          {title && titleRate(title) && <small>Taxa do dia: {titleRate(title)}</small>}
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
      {titles.isSuccess && fetched.length > 0 && title && !onSale && (
        <p className="alert warning" role="status">
          O {title.label} não estava à venda em {brDate(start)}. Escolha outra data ou outro título.
        </p>
      )}
      {titles.isSuccess && !fetched.length && (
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
        <button type="submit" className="primary" disabled={saving.isPending || !onSale}>
          {purchase ? 'Salvar' : 'Registrar'}
        </button>
      </div>
    </form>
  )
}
