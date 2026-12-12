import { useState, type FormEvent } from 'react'
import { useAddPartialRedemption, useRedeem, type FixedIncome } from '../api/queries'
import { brDate, brl, decimalField, todayIso } from '../format'

/**
 * Taking money out of one running investment: an amount is a partial
 * redemption; "Resgatar tudo" is the total one, which ends it. Used in the
 * investment's own dialog and in "Nova operação" (with `onDone` and `onCancel`).
 */
export function RedemptionForm({
  investment: f,
  onDone,
  onCancel,
}: {
  investment: FixedIncome
  onDone?: () => void
  onCancel?: () => void
}) {
  const today = todayIso()
  const [day, setDay] = useState(today)
  const [gross, setGross] = useState('')
  const [all, setAll] = useState(false)
  const [invalid, setInvalid] = useState<string | null>(null)
  const addPartial = useAddPartialRedemption()
  const redeem = useRedeem()
  const busy = addPartial.isPending || redeem.isPending
  const error = invalid ?? addPartial.error?.message ?? redeem.error?.message ?? null

  function submit(event: FormEvent) {
    event.preventDefault()
    setInvalid(null)
    addPartial.reset()
    redeem.reset()
    // Everything is the total redemption, not a withdrawal of the whole value:
    // the API values it on that day itself, and the investment is then over.
    if (all) {
      redeem.mutate({ id: f.id, day }, { onSuccess: onDone })
      return
    }
    let value: string
    try {
      value = decimalField('Valor resgatado', gross)
    } catch (e) {
      setInvalid((e as Error).message)
      return
    }
    addPartial.mutate(
      { id: f.id, date: day, gross: value },
      {
        onSuccess: () => {
          setGross('')
          onDone?.()
        },
      },
    )
  }

  return (
    <>
      {error && (
        <p className="alert error" role="alert">
          {error}
        </p>
      )}
      <form onSubmit={submit} className="inline-form">
        <label>
          Data
          <input type="date" required min={f.start} max={today} value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        <label>
          Valor resgatado, bruto (R$)
          {/* With "tudo", the value as of the last CDI: the API computes the chosen day's own. */}
          <input
            inputMode="decimal"
            value={all ? (f.gross == null ? '' : brl(f.gross).replace('R$ ', '')) : gross}
            onChange={(e) => setGross(e.target.value)}
            placeholder={all ? 'Tudo' : '1.000,00'}
            readOnly={all}
          />
        </label>
        {onCancel && (
          <button type="button" onClick={onCancel}>
            Cancelar
          </button>
        )}
        <button type="submit" className="primary" disabled={busy}>
          Resgatar
        </button>
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Resgatar tudo
        </label>
      </form>
      <small>
        {all
          ? `Encerra a aplicação na data escolhida. O valor acima é o${f.as_of ? ` de ${brDate(f.as_of)}, último dia com CDI publicado` : ' mais recente'}; o do dia do resgate é calculado ao resgatar.`
          : 'Valor antes do IR e do IOF, como aparece no extrato do banco. O restante continua rendendo; cada resgate paga IR só sobre a parte do rendimento que ele levou.'}
      </small>
    </>
  )
}
