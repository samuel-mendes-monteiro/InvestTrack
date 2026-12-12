import type { Schemas } from '../api/queries'
import { sumDecimals } from '../format'

/**
 * Stocks, FIIs and ETFs at the current quotes, plus fixed income and Tesouro
 * net of taxes: the Patrimônio card's number. Added exactly; null (a position
 * without a quote, or fixed income or Tesouro still being valued) stays
 * unknown instead of becoming a smaller, wrong total.
 */
export function netWorth(totals: Schemas['PortfolioTotals']): string | null {
  const parts = [totals.current_value, totals.fixed_income, totals.treasury]
  if (parts.some((p) => p == null)) return null
  return sumDecimals(parts as string[])
}
