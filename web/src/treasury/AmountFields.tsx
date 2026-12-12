import { brl, quantity } from '../format'
import { asTyped, useAmounts } from './amounts'

/** The price line (with "Ajustar preço"), units and total, inside a .grid2. */
export function AmountFields({
  amounts: a,
  note = '',
  unitsHint,
}: {
  amounts: ReturnType<typeof useAmounts>
  /** After "R$ X por título", e.g. where the price comes from. */
  note?: string
  unitsHint: string
}) {
  return (
    <>
      {a.dayPrice && a.custom == null && (
        <p className="span2 muted small">
          {`${brl(a.dayPrice)} por título${note} `}
          <button type="button" className="link" onClick={() => a.setCustom(asTyped(a.dayPrice!))}>
            Ajustar preço
          </button>
        </p>
      )}
      {a.custom != null && (
        <label className="span2">
          Preço por título (R$)
          <input inputMode="decimal" value={a.custom} onChange={(e) => a.setCustom(e.target.value)} />
          <small>
            O do seu extrato.{' '}
            <button type="button" className="link" onClick={() => a.setCustom(null)}>
              Usar o preço do dia
            </button>
          </small>
        </label>
      )}
      <label>
        Quantidade
        <input
          inputMode="decimal"
          value={a.unitsText}
          onChange={(e) => a.setTyped({ field: 'units', text: e.target.value })}
          placeholder="0,5"
        />
        <small>{unitsHint}</small>
      </label>
      <label>
        Valor total (R$)
        <input
          inputMode="decimal"
          value={a.totalText}
          onChange={(e) => a.setTyped({ field: 'total', text: e.target.value })}
          placeholder="1.000,00"
        />
        {a.typed.field === 'total' && a.units && a.total && (
          <small>{`${quantity(a.units)} título(s) = ${brl(a.total)}.`}</small>
        )}
      </label>
    </>
  )
}
