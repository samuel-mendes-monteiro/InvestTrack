import { useState, type FormEvent } from 'react'
import {
  useCreateTreasury,
  useTreasuryTitles,
  useUpdateTreasury,
  type Schemas,
  type TreasuryInput,
  type TreasuryPurchase,
} from '../api/queries'
import { brDate, brDecimal, brl, decimalField, multiplyDecimals, parseDecimal, quantity, todayIso } from '../format'
import { WalletLine } from '../wallets/WalletLine'
import { rateText } from './rate'

type Title = Schemas['TreasuryTitleOut']

const keyOf = (t: Pick<Title, 'kind' | 'maturity'>) => `${t.kind}|${t.maturity}`

const titleRate = (t: Title) => rateText(t.kind, t.rate_buy)

// Shown as typed in Brazil ("2624,47"), not as the API sends it ("2624.47").
const asTyped = (value: string) => quantity(value).replace(/\./g, '')

/** The Tesouro takes no purchase under R$ 30 (and none under 0,01 título). */
const MINIMUM = '30'

/** A decimal string times 10^8, truncated: enough places for a price and a quantity. */
function scaled(value: string): bigint {
  const [whole, fraction = ''] = value.replace('-', '').split('.')
  return BigInt(whole + fraction.padEnd(8, '0').slice(0, 8))
}

/** How many hundredths of a title `total` buys at `price`, rounded down, e.g. "0.38". */
function unitsFor(total: string, price: string): string {
  const hundredths = (scaled(total) * 100n) / scaled(price)
  const digits = hundredths.toString().padStart(3, '0')
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`.replace(/\.?0+$/, '')
}

/** What `units` cost at `price`, in reais (rounded to cents when shown). */
const costOf = (units: string, price: string) => multiplyDecimals(units, price)

const parsed = (text: string): string | null => {
  try {
    return text.trim() ? parseDecimal(text) : null
  } catch {
    return null
  }
}

/**
 * A Tesouro Direto purchase, inside NewOperationDialog. The titles come from
 * the Tesouro's own prices for the purchase day, and the purchase is made at
 * that day's price, as on the Tesouro's site. The user types either the
 * units or the total in reais, and the other one follows: a total buys whole
 * hundredths of a title, rounded down. With `purchase`, it edits that
 * purchase: it starts from what was paid, at the price paid, and its wallet
 * and sales stay. "Ajustar preço" lets the price match the broker's statement
 * (the Tesouro may reprice during the day, and an order after hours takes the
 * next business day's price).
 */
export function TreasuryForm({ onClose, purchase }: { onClose: () => void; purchase?: TreasuryPurchase }) {
  const today = todayIso()
  const [start, setStart] = useState(purchase?.start ?? today)
  const [chosen, setChosen] = useState<string | null>(purchase ? keyOf(purchase) : null)
  // What the user typed last, units or reais; the other field follows it.
  const [typed, setTyped] = useState<{ field: 'units' | 'total'; text: string }>({
    field: 'units',
    text: purchase ? asTyped(purchase.quantity) : '',
  })
  // null: the day's price (or the price paid, when editing). Text: the user's own.
  const [custom, setCustom] = useState<string | null>(null)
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
  // Editing the same title on the same day keeps the price that was paid.
  const unchanged = purchase && title && keyOf(title) === keyOf(purchase) && start === purchase.start
  const dayPrice = title ? (unchanged ? purchase.unit_price : title.pu_buy) : null
  const price = custom != null ? parsed(custom) : dayPrice

  const entered = parsed(typed.text)
  const units = entered && price ? (typed.field === 'units' ? entered : unitsFor(entered, price)) : null
  const cost = units && price ? costOf(units, price) : null
  const unitsText = typed.field === 'units' ? typed.text : units ? quantity(units) : ''
  const totalText = typed.field === 'total' ? typed.text : cost ? brDecimal(cost) : ''
  const tooSmall = cost != null && scaled(cost) < scaled(MINIMUM)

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
        quantity: units ?? decimalField('Quantidade', unitsText),
        unit_price: custom != null ? decimalField('Preço por título', custom) : dayPrice!,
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
          <select value={title ? keyOf(title) : ''} onChange={(e) => {
              setChosen(e.target.value)
              setCustom(null) // another title has its own price
            }} disabled={!list.length}>
            {list.map((t) => (
              <option key={keyOf(t)} value={keyOf(t)}>
                {t.label}
              </option>
            ))}
          </select>
          {title && dayPrice && custom == null && (
            <small>
              {brl(dayPrice)} por título{titleRate(title) && ` · taxa do dia: ${titleRate(title)}`}{' '}
              <button type="button" className="link" onClick={() => setCustom(asTyped(dayPrice))}>
                Ajustar preço
              </button>
            </small>
          )}
        </label>
        {custom != null && (
          <label>
            Preço por título (R$)
            <input inputMode="decimal" value={custom} onChange={(e) => setCustom(e.target.value)} />
            <small>
              O do seu extrato.{' '}
              <button type="button" className="link" onClick={() => setCustom(null)}>
                Usar o preço do dia
              </button>
            </small>
          </label>
        )}
        <label>
          Quantidade
          <input
            inputMode="decimal"
            value={unitsText}
            onChange={(e) => setTyped({ field: 'units', text: e.target.value })}
            placeholder="0,5"
          />
          <small>Em centésimos de título, como no Tesouro.</small>
        </label>
        <label>
          Valor total (R$)
          <input
            inputMode="decimal"
            value={totalText}
            onChange={(e) => setTyped({ field: 'total', text: e.target.value })}
            placeholder="1.000,00"
          />
          {typed.field === 'total' && units && cost && (
            <small>{`${quantity(units)} título(s) saem por ${brl(cost)}.`}</small>
          )}
        </label>
      </div>
      {tooSmall && (
        <p className="alert warning" role="status">
          O Tesouro só aceita compras a partir de {brl(MINIMUM)}.
        </p>
      )}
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
        <button type="submit" className="primary" disabled={saving.isPending || !onSale || tooSmall}>
          {purchase ? 'Salvar' : 'Registrar'}
        </button>
      </div>
    </form>
  )
}
