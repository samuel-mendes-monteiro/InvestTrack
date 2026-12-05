import type { Schemas } from '../api/queries'

export const MONTH_ABBR = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
export const MONTH_NAMES = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
]

export const TAX_CLASSES: Record<Schemas['TaxClass'], string> = {
  STOCK: 'Ação',
  UNIT: 'Unit',
  ETF: 'ETF',
  BDR: 'BDR',
  FII: 'FII',
  FIXED_INCOME_ETF: 'ETF de renda fixa',
}

/** Monthly stock sales up to this are exempt from income tax. */
export const EXEMPTION_LIMIT = '20000'

/** "2026-02-27" -> "27/02". */
export function dayMonth(iso: string): string {
  const [, month, day] = iso.slice(0, 10).split('-')
  return `${day}/${month}`
}
