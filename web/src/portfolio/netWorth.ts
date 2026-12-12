import type { Schemas } from '../api/queries'
import { sumDecimals } from '../format'

/**
 * Stocks, FIIs and ETFs at the current quotes, plus fixed income net of taxes:
 * the Patrimônio card's number. Added exactly; null (a position without a
 * quote, or fixed income still being valued) stays unknown instead of becoming
 * a smaller, wrong total.
 */
export function netWorth(totals: Schemas['PortfolioTotals']): string | null {
  const fixed = fixedIncome(totals)
  if (totals.current_value == null || fixed == null) return null
  return sumDecimals([totals.current_value, fixed])
}

/** Fixed income and Tesouro Direto together, net: what the screens call "renda fixa". */
export function fixedIncome(totals: Schemas['PortfolioTotals']): string | null {
  if (totals.fixed_income == null || totals.treasury == null) return null
  return sumDecimals([totals.fixed_income, totals.treasury])
}
