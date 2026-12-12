import { useState, type FormEvent } from 'react'
import {
  useCreateTreasury,
  useTreasuryTitles,
  useUpdateTreasury,
  type Schemas,
  type TreasuryInput,
  type TreasuryPurchase,
} from '../api/queries'
import { brDate, brl, multiplyDecimals, todayIso } from '../format'
import { WalletLine } from '../wallets/WalletLine'
import { AmountFields } from './AmountFields'
import { asTyped, scaled, useAmounts } from './amounts'
import { rateText } from './rate'

type Title = Schemas['TreasuryTitleOut']

const keyOf = (t: Pick<Title, 'kind' | 'maturity'>) => `${t.kind}|${t.maturity}`

const titleRate = (t: Title) => rateText(t.kind, t.rate_buy)

/** The Tesouro takes no purchase under R$ 30, and none under 0,01 título. */
const MINIMUM = '30'
const HUNDREDTH = '0.01'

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
  const amounts = useAmounts(dayPrice, purchase ? asTyped(purchase.quantity) : '')
  // For a title worth over R$ 3.000 (the Selic's is near R$ 20.000) 0,01 título costs more than R$ 30.
  const hundredthCost = dayPrice ? multiplyDecimals(HUNDREDTH, dayPrice) : null
  const hundredthRules = hundredthCost != null && scaled(hundredthCost) > scaled(MINIMUM)
  const tooSmall =
    amounts.units != null &&
    amounts.total != null &&
    (scaled(amounts.units) < scaled(HUNDREDTH) || scaled(amounts.total) < scaled(MINIMUM))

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
        ...amounts.body(),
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
              amounts.setCustom(null) // another title has its own price
            }} disabled={!list.length}>
            {list.map((t) => (
              <option key={keyOf(t)} value={keyOf(t)}>
                {t.label}
              </option>
            ))}
          </select>
          {title && titleRate(title) && <small>Taxa do dia: {titleRate(title)}</small>}
        </label>
        <AmountFields amounts={amounts} unitsHint="Em centésimos de título, como no Tesouro." />
      </div>
      {tooSmall && (
        <p className="alert warning" role="status">
          {hundredthRules && title
            ? `O mínimo do ${title.label} é 0,01 título: ${brl(hundredthCost)}.`
            : `O Tesouro só aceita compras a partir de ${brl(MINIMUM)}.`}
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
