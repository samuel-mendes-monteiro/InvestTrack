import { useState } from 'react'
import { brDecimal, decimalField, multiplyDecimals, parseDecimal, quantity } from '../format'

// Shown as typed in Brazil ("2624,47"), not as the API sends it ("2624.47").
export const asTyped = (value: string) => quantity(value).replace(/\./g, '')

/** A decimal string times 10^8, truncated: enough places for a price and a quantity. */
export function scaled(value: string): bigint {
  const [whole, fraction = ''] = value.replace('-', '').split('.')
  return BigInt(whole + fraction.padEnd(8, '0').slice(0, 8))
}

/** How many hundredths of a title `total` buys at `price`, rounded down, e.g. "0.38". */
export function unitsFor(total: string, price: string): string {
  const hundredths = (scaled(total) * 100n) / scaled(price)
  const digits = hundredths.toString().padStart(3, '0')
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`.replace(/\.?0+$/, '')
}

const parsed = (text: string): string | null => {
  try {
    return text.trim() ? parseDecimal(text) : null
  } catch {
    return null
  }
}

/**
 * The units and the total of a Tesouro purchase or sale, at a price per
 * title. The user types either the units or the total in reais, and the
 * other one follows: a total takes whole hundredths of a title, rounded
 * down. The price is the Tesouro's of the day unless the user adjusts it to
 * the broker's statement (the Tesouro may reprice during the day, and an
 * order after hours takes the next business day's price).
 */
export function useAmounts(dayPrice: string | null, initialUnits = '') {
  // What the user typed last, units or reais; the other field follows it.
  const [typed, setTyped] = useState<{ field: 'units' | 'total'; text: string }>({
    field: 'units',
    text: initialUnits,
  })
  // null: the day's price. Text: the user's own.
  const [custom, setCustom] = useState<string | null>(null)

  const price = custom != null ? parsed(custom) : dayPrice
  const entered = parsed(typed.text)
  const units = entered && price ? (typed.field === 'units' ? entered : unitsFor(entered, price)) : null
  const total = units && price ? multiplyDecimals(units, price) : null

  return {
    typed,
    setTyped,
    custom,
    setCustom,
    dayPrice,
    units,
    total,
    unitsText: typed.field === 'units' ? typed.text : units ? quantity(units) : '',
    totalText: typed.field === 'total' ? typed.text : total ? brDecimal(total) : '',
    /** For the request; throws a Portuguese message for a field that can't be read. */
    body: () => ({
      quantity: units ?? decimalField('Quantidade', typed.field === 'units' ? typed.text : ''),
      unit_price: custom != null ? decimalField('Preço por título', custom) : (dayPrice ?? decimalField('Preço por título', '')),
    }),
  }
}
