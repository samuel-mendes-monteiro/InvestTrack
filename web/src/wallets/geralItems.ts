import type { FixedIncome, Operation } from '../api/queries'

/** One asset still in Geral: a ticker's trades, or one fixed income investment. */
export type Item = { key: string; name: string; tag?: string; detail: string; opIds: number[]; fiId?: number }

/** What is in Geral itself (no wallet), by asset: what a new wallet can take. */
export function geralItems(
  operations: Operation[],
  investments: FixedIncome[],
  brl: (value: string) => string,
): Item[] {
  const byTicker = new Map<string, number[]>()
  for (const o of operations) {
    if (o.wallet_id !== null) continue
    byTicker.set(o.ticker, [...(byTicker.get(o.ticker) ?? []), o.id])
  }
  const trades = [...byTicker].map(([ticker, ids]) => ({
    key: `op-${ticker}`,
    name: ticker,
    detail: ids.length === 1 ? '1 operação' : `${ids.length} operações`,
    opIds: ids,
  }))
  const fixed = investments
    .filter((f) => f.wallet_id === null)
    .map((f) => ({ key: `fi-${f.id}`, name: f.name, tag: f.product, detail: `${brl(f.amount)} aplicados`, opIds: [], fiId: f.id }))
  return [...trades, ...fixed].sort((a, b) => a.name.localeCompare(b.name))
}
