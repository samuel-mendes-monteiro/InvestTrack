import type { Wallet } from '../api/queries'

const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

/** "2030-12-01" -> "dez/2030". */
export function monthLabel(goalMonth: string): string {
  const [year, month] = goalMonth.split('-')
  return `${MONTHS[Number(month) - 1]}/${year}`
}

/** "até dez/2030 (49 meses)"; once the month has passed there is no count left to show. */
export function deadlineText(wallet: Pick<Wallet, 'goal_month' | 'months_left'>): string | null {
  if (!wallet.goal_month) return null
  const until = `até ${monthLabel(wallet.goal_month)}`
  const left = wallet.months_left
  if (!left) return until
  return `${until} (${left} ${left === 1 ? 'mês' : 'meses'})`
}

/** The bar's fill, 0 to 100: the percentage itself may pass 100, the bar may not. */
export function barPercent(progress: string | null): number {
  return Math.min(100, Math.max(0, Number(progress ?? 0)))
}
