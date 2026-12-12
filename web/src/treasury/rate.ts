import type { Schemas } from '../api/queries'
import { quantity } from '../format'

/** The Tesouro's rate as its site shows it: "IPCA + 7,46% a.a.", "13,65% a.a.". */
export function rateText(kind: Schemas['TitleKind'], rate: string | null | undefined): string | null {
  if (rate == null) return null
  const r = quantity(rate)
  if (kind === 'SELIC') return `Selic + ${r}% a.a.`
  if (kind === 'PREFIXADO' || kind === 'PREFIXADO_JS') return `${r}% a.a.`
  return `IPCA + ${r}% a.a.`
}

/**
 * Educa+ and Renda+ pay monthly installments from January of the year in
 * their name until the maturity. The app doesn't count those payments yet.
 */
export function payingInstallments(t: Pick<Schemas['TreasuryOut'], 'kind' | 'label'>, today: string): boolean {
  if (t.kind !== 'EDUCA' && t.kind !== 'RENDA') return false
  const year = Number(t.label.slice(-4))
  return today >= `${year}-01-01`
}
