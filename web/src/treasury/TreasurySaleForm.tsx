import { useState, type FormEvent } from 'react'
import { useSellTreasury, useTreasury, useTreasuryHistory, type TreasurySaleInput } from '../api/queries'
import { brDate, decimalField, quantity, todayIso } from '../format'

// Shown as typed in Brazil ("2624,47"), not as the API sends it ("2624.47").
const asTyped = (value: string) => quantity(value).replace(/\./g, '')

/** Ten days back: the last price on or before a day is always among them, holidays included. */
function tenDaysBefore(day: string): string {
  const d = new Date(`${day}T12:00:00`)
  d.setDate(d.getDate() - 10)
  return todayIso(d)
}

/**
 * Selling units of a purchase back to the Tesouro (an early redemption),
 * inside NewOperationDialog. The price fills in with the Tesouro's buy-back
 * price of that day (editable: the broker's statement has the exact one).
 * The API checks the units were still held that day.
 */
export function TreasurySaleForm({ onClose }: { onClose: () => void }) {
  const today = todayIso()
  const purchases = useTreasury()
  const sell = useSellTreasury()
  const [chosen, setChosen] = useState<number | null>(null)
  const [day, setDay] = useState(today)
  const [count, setCount] = useState('')
  const [price, setPrice] = useState<string | null>(null) // null: the day's price, untouched
  const [invalid, setInvalid] = useState<string | null>(null)

  const held = (purchases.data ?? []).filter((t) => t.status === 'ACTIVE')
  const purchase = held.find((t) => t.id === chosen) ?? held[0]
  const validDay = /^\d{4}-\d{2}-\d{2}$/.test(day)
  const history = useTreasuryHistory(purchase && validDay ? purchase : null, validDay ? tenDaysBefore(day) : today)
  const quote = history.data?.points.filter((p) => p.date <= day).at(-1)
  const shownPrice = price ?? (quote ? asTyped(quote.pu_sell) : '')

  if (purchases.isPending) return <p className="muted">Carregando suas compras…</p>
  if (purchases.isError) return <p className="alert error">{purchases.error.message}</p>
  if (!purchase) {
    return (
      <p className="muted">Nenhum título do Tesouro para vender. Registre uma compra primeiro, na aba Compra.</p>
    )
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    let body: TreasurySaleInput
    try {
      body = {
        date: day,
        quantity: decimalField('Quantidade', count),
        unit_price: decimalField('Preço unitário', shownPrice),
      }
    } catch (e) {
      setInvalid((e as Error).message)
      return
    }
    setInvalid(null)
    sell.mutate({ id: purchase!.id, body }, { onSuccess: onClose })
  }

  const error = invalid ?? sell.error?.message ?? null

  return (
    <form onSubmit={submit} className="stack">
      <div className="grid2">
        <label className="span2">
          Compra
          <select
            value={purchase.id}
            onChange={(e) => {
              setChosen(Number(e.target.value))
              setPrice(null) // another title has another price
            }}
          >
            {held.map((t) => (
              <option key={t.id} value={t.id}>
                {`${t.label} · comprado em ${brDate(t.start)} · ${quantity(t.held)} título(s)`}
              </option>
            ))}
          </select>
        </label>
        <label>
          Data da venda
          <input
            type="date"
            required
            min={purchase.start}
            max={today < purchase.maturity ? today : purchase.maturity}
            value={day}
            onChange={(e) => {
              setDay(e.target.value)
              setPrice(null) // a new day brings its own price
            }}
          />
        </label>
        <label>
          Quantidade
          <input inputMode="decimal" value={count} onChange={(e) => setCount(e.target.value)} placeholder="0,5" />
          <small>Em centésimos de título. Você tem {quantity(purchase.held)}.</small>
        </label>
        <label>
          Preço unitário (R$)
          <input inputMode="decimal" value={shownPrice} onChange={(e) => setPrice(e.target.value)} />
          {quote && price == null && <small>Preço de recompra do Tesouro em {brDate(quote.date)}.</small>}
        </label>
      </div>
      <p className="muted small">
        O Tesouro recompra pelo preço do dia. IR, IOF e custódia saem do ganho de cada título vendido, como na compra.
      </p>
      {error && (
        <p className="alert error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="button" onClick={onClose}>
          Cancelar
        </button>
        <button type="submit" className="primary" disabled={sell.isPending}>
          Vender
        </button>
      </div>
    </form>
  )
}
