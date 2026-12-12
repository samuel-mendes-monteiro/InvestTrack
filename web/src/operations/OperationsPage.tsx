import { useState } from 'react'
import { Link } from 'react-router'
import {
  useDeleteOperation,
  useDeleteTreasury,
  useDeleteTreasurySale,
  useFixedIncome,
  useMoveFixedIncome,
  useMoveOperations,
  useMoveTreasury,
  useOperations,
  useTreasury,
  type FixedIncome,
  type Operation,
  type TreasuryPurchase,
} from '../api/queries'
import { useConfirm } from '../components/useConfirm'
import { ListIcon } from '../components/Icons'
import { Metric } from '../components/Metric'
import { Modal } from '../components/Modal'
import { FixedIncomeForm } from '../fixed-income/FixedIncomeForm'
import { InvestmentDialog } from '../fixed-income/InvestmentDialog'
import { TreasuryForm } from '../treasury/TreasuryForm'
import { useDeleteInvestment } from '../fixed-income/useDeleteInvestment'
import { brDate, multiplyDecimals, sumDecimals } from '../format'
import { usePrivateFormat } from '../privacy'
import { OP_TYPES } from '../labels'
import { ImportDialog } from './ImportDialog'
import { OperationForm } from './OperationForm'
import { MoveSelect } from '../wallets/MoveSelect'
import { useWalletName } from '../wallets/useWalletName'
import { useSelectedWallet } from '../wallets/selection'
import { StockEvents } from './StockEvents'

/** Money that went in (a buy, with fees) or came out (a sale, net of fees). */
function total(o: Operation): string {
  const gross = multiplyDecimals(o.quantity, o.price)
  return o.op_type === 'BUY' ? sumDecimals([gross, o.fees]) : sumDecimals([gross, `-${o.fees}`])
}

/**
 * One line of the history: a trade, money into or out of fixed income, or a
 * Tesouro purchase or sale. Fixed income has no quantity, price or fees: only
 * the amount that moved. Tesouro has units and a price, but no fees.
 */
type Row = {
  key: string
  date: string
  type: string
  moneyIn: boolean
  asset: string
  tag?: string
  quantity?: string
  price?: string
  fees?: string
  total: string | null
  walletId: number | null
  op?: Operation
  fi?: { investment: FixedIncome; redemption: boolean }
  td?: { purchase: TreasuryPurchase; sale: boolean; saleId?: number }
}

function operationRow(o: Operation): Row {
  return {
    key: `op-${o.id}`,
    date: o.date,
    type: OP_TYPES[o.op_type],
    moneyIn: o.op_type === 'BUY',
    asset: o.ticker,
    quantity: o.quantity,
    price: o.price,
    fees: o.fees,
    total: total(o),
    walletId: o.wallet_id,
    op: o,
  }
}

/**
 * The application, each partial redemption, and the end: redeemed, or
 * matured. The end is out at its gross value, as the TWR counts it; null
 * while the CDI is still being downloaded.
 */
function fixedIncomeRows(f: FixedIncome): Row[] {
  const base = { asset: f.name, tag: f.product }
  const out = (key: string, date: string, type: string, value: string | null): Row => ({
    ...base,
    key: `fi-${f.id}-${key}`,
    date,
    type,
    moneyIn: false,
    total: value,
    walletId: f.wallet_id,
    fi: { investment: f, redemption: true },
  })
  const rows: Row[] = [
    {
      ...base,
      key: `fi-${f.id}-start`,
      date: f.start,
      type: 'Aplicação',
      moneyIn: true,
      total: f.amount,
      walletId: f.wallet_id,
      fi: { investment: f, redemption: false },
    },
    ...f.partial_redemptions.map((p) => out(`partial-${p.id}`, p.date, 'Resgate', p.gross)),
  ]
  if (f.redeemed_on) rows.push(out('end', f.redeemed_on, 'Resgate total', f.gross))
  else if (f.status === 'MATURED') rows.push(out('end', f.maturity, 'Vencimento', f.gross))
  return rows
}

/** The purchase, each sale back to the Tesouro, and the maturity if it was held to the end. */
function treasuryRows(t: TreasuryPurchase): Row[] {
  const base = { asset: t.label, tag: 'Tesouro', walletId: t.wallet_id }
  const rows: Row[] = [
    {
      ...base,
      key: `td-${t.id}-start`,
      date: t.start,
      type: 'Compra',
      moneyIn: true,
      quantity: t.quantity,
      price: t.unit_price,
      total: multiplyDecimals(t.quantity, t.unit_price),
      td: { purchase: t, sale: false },
    },
    ...t.sales.map((sale) => ({
      ...base,
      key: `td-${t.id}-sale-${sale.id}`,
      date: sale.date,
      type: 'Venda',
      moneyIn: false,
      quantity: sale.quantity,
      price: sale.unit_price,
      total: sale.gross,
      td: { purchase: t, sale: true, saleId: sale.id },
    })),
    // Semiannual interest: money out like a sale, gross, on the units held the day before.
    ...t.coupons.map((coupon) => ({
      ...base,
      key: `td-${t.id}-coupon-${coupon.date}`,
      date: coupon.date,
      type: 'Juros',
      moneyIn: false,
      quantity: coupon.quantity,
      total: coupon.gross,
      td: { purchase: t, sale: true },
    })),
  ]
  if (t.status === 'MATURED') {
    rows.push({
      ...base,
      key: `td-${t.id}-end`,
      date: t.maturity,
      type: 'Vencimento',
      moneyIn: false,
      total: t.gross,
      td: { purchase: t, sale: true },
    })
  }
  return rows
}

export function OperationsPage() {
  const { brl, quantity } = usePrivateFormat()
  const operations = useOperations()
  // Not waited for: the trades show at once, and fixed income joins them when it arrives.
  const fixedIncome = useFixedIncome()
  const treasury = useTreasury()
  const moveTd = useMoveTreasury()
  const removeTd = useDeleteTreasury()
  const undoSale = useDeleteTreasurySale()
  const [checkedTd, setCheckedTd] = useState<number[]>([])
  const [editingTd, setEditingTd] = useState<number | null>(null)
  const remove = useDeleteOperation()
  const move = useMoveOperations()
  const moveFi = useMoveFixedIncome()
  const deleteFi = useDeleteInvestment()
  const selectedWallet = useSelectedWallet()
  const walletName = useWalletName()
  const [checked, setChecked] = useState<number[]>([])
  // Investments by id: an investment shows as several rows (application,
  // redemptions, end) but moves whole, so its rows are checked together.
  const [checkedFi, setCheckedFi] = useState<number[]>([])
  const confirm = useConfirm()
  const [asset, setAsset] = useState('')
  const [editing, setEditing] = useState<Operation | null>(null)
  // By id: the dialogs read the refetched investment after each change.
  const [editingFi, setEditingFi] = useState<number | null>(null)
  const [redeemingFi, setRedeemingFi] = useState<number | null>(null)
  const [importing, setImporting] = useState(false)

  if (operations.isPending) return <p className="muted">Carregando operações…</p>
  if (operations.isError) return <p className="alert error">{operations.error.message}</p>

  const investments = fixedIncome.data ?? []
  const purchases = treasury.data ?? []
  const all = [
    ...operations.data.map(operationRow),
    ...investments.flatMap(fixedIncomeRows),
    ...purchases.flatMap(treasuryRows),
  ]

  const importButton = (
    <button className={all.length ? '' : 'primary'} onClick={() => setImporting(true)}>
      Importar extrato da B3
    </button>
  )
  const importDialog = importing && <ImportDialog onClose={() => setImporting(false)} />

  if (!all.length) {
    return (
      <div className="page">
        <section className="card empty-card">
          <span className="feature-icon">
            <ListIcon />
          </span>
          <h2>Nenhuma operação registrada</h2>
          <p className="muted">
            Importe o extrato de negociação da B3 para trazer todo o histórico de uma vez, ou registre uma compra em
            “Nova operação”.
          </p>
          {importButton}
          <Link className="card-link" to="/ajuda/importar-b3">
            Como importar o histórico da B3 →
          </Link>
        </section>
        {importDialog}
      </div>
    )
  }

  const assets = [...new Set(all.map((r) => r.asset))].sort()
  // Newest first: the last trades are the ones being checked or fixed.
  // Same day: the later id (trades) or key (an investment's own steps) first.
  const shown = all
    .filter((r) => !asset || r.asset === asset)
    .sort((a, b) => b.date.localeCompare(a.date) || (b.op?.id ?? 0) - (a.op?.id ?? 0) || b.key.localeCompare(a.key))
  const amounts = (moneyIn: boolean) =>
    sumDecimals(shown.filter((r) => r.moneyIn === moneyIn && r.total != null).map((r) => r.total!))
  const fees = sumDecimals(shown.flatMap((r) => (r.fees ? [r.fees] : [])))
  const fiEditing = investments.find((f) => f.id === editingFi)
  const checkedOps = shown.flatMap((r) => (r.op && checked.includes(r.op.id) ? [r.op] : []))
  const checkedFis = investments.filter((f) => checkedFi.includes(f.id) && shown.some((r) => r.fi?.investment.id === f.id))
  const checkedTds = purchases.filter((t) => checkedTd.includes(t.id) && shown.some((r) => r.td?.purchase.id === t.id))
  const moving = move.isPending || moveFi.isPending || moveTd.isPending
  const selectedCount = checkedOps.length + checkedFis.length + checkedTds.length

  function clearSelection() {
    setChecked([])
    setCheckedFi([])
    setCheckedTd([])
  }

  /** Trades go in one request; each investment has its own (there are few). */
  function moveChecked(walletId: number | null) {
    const ids = checkedOps.map((o) => o.id).sort((a, b) => a - b)
    Promise.all([
      ids.length ? move.mutateAsync({ ids, walletId }) : null,
      ...checkedFis.map((f) => moveFi.mutateAsync({ id: f.id, walletId })),
      ...checkedTds.map((t) => moveTd.mutateAsync({ id: t.id, walletId })),
    ]).then(
      clearSelection,
      () => {}, // the banner above the table shows the error
    )
  }
  const fiRedeeming = investments.find((f) => f.id === redeemingFi)
  const tdEditing = purchases.find((t) => t.id === editingTd)

  async function confirmUndoSale(t: TreasuryPurchase, saleId: number) {
    const sale = t.sales.find((s) => s.id === saleId)!
    const message = `Venda de ${quantity(sale.quantity)} ${t.label} em ${brDate(sale.date)}. Os títulos voltam para a compra.`
    if (await confirm({ title: 'Desfazer venda?', message, confirmLabel: 'Desfazer venda' })) {
      undoSale.mutate({ id: t.id, saleId })
    }
  }

  async function confirmDeleteTd(t: TreasuryPurchase) {
    const message = `${t.label} comprado em ${brDate(t.start)}, com as vendas dele. Isso não pode ser desfeito.`
    if (await confirm({ title: 'Apagar compra?', message, confirmLabel: 'Apagar' })) removeTd.mutate(t.id)
  }

  async function confirmDelete(o: Operation) {
    const what = `${OP_TYPES[o.op_type]} de ${quantity(o.quantity)} ${o.ticker} em ${brDate(o.date)}`
    if (await confirm({ title: 'Apagar operação?', message: `${what}. Isso não pode ser desfeito.` })) remove.mutate(o.id)
  }

  return (
    <div className="page">
      {move.isError && (
        <p className="alert error" role="alert">
          Não foi possível mover: {move.error.message}
        </p>
      )}
      {moveTd.isError && (
        <p className="alert error" role="alert">
          Não foi possível mover: {moveTd.error.message}
        </p>
      )}
      {undoSale.isError && (
        <p className="alert error" role="alert">
          Não foi possível desfazer: {undoSale.error.message}
        </p>
      )}
      {removeTd.isError && (
        <p className="alert error" role="alert">
          Não foi possível apagar: {removeTd.error.message}
        </p>
      )}
      {moveFi.isError && (
        <p className="alert error" role="alert">
          Não foi possível mover: {moveFi.error.message}
        </p>
      )}
      {deleteFi.remove.isError && (
        <p className="alert error" role="alert">
          Não foi possível apagar: {deleteFi.remove.error.message}
        </p>
      )}
      {remove.isError && (
        <p className="alert error" role="alert">
          Não foi possível apagar: {remove.error.message}
        </p>
      )}

      {/* Totals of what the table shows: with a ticker chosen, that ticker's. */}
      <div className="metrics">
        <Metric label="Operações" value={String(shown.length)} detail={asset || `${assets.length} ativos`} />
        <Metric
          label="Total comprado"
          value={brl(amounts(true))}
          help="Quantidade × preço, mais as taxas. Inclui o que foi aplicado em renda fixa e no Tesouro."
        />
        <Metric
          label="Total vendido"
          value={brl(amounts(false))}
          help="Quantidade × preço, menos as taxas. Inclui os resgates e vencimentos da renda fixa e as vendas, juros semestrais e vencimentos do Tesouro, pelo valor bruto."
        />
        <Metric
          label="Taxas pagas"
          value={brl(fees)}
          help="Corretagem e emolumentos registrados. O extrato da B3 não traz taxas: as operações importadas entram com zero."
        />
      </div>

      <section className="card" aria-labelledby="ops-title">
        <div className="card-head ops-head">
          <h2 id="ops-title">Histórico</h2>
          {/* With rows checked, the tools turn into what can be done with them:
              the bar swaps in place instead of growing a control. */}
          {selectedCount > 0 ? (
            <div className="ops-tools ops-selection">
              <span role="status">
                {selectedCount} {selectedCount === 1 ? 'selecionado' : 'selecionados'}
              </span>
              <MoveSelect
                current={[
                  ...checkedOps.map((o) => o.wallet_id),
                  ...checkedFis.map((f) => f.wallet_id),
                  ...checkedTds.map((t) => t.wallet_id),
                ]}
                disabled={moving}
                onMove={moveChecked}
              />
              <button onClick={clearSelection}>Limpar seleção</button>
            </div>
          ) : (
            <div className="ops-tools">
              <label className="inline year-select">
                Ativo
                <select value={asset} onChange={(e) => setAsset(e.target.value)}>
                  <option value="">Todos</option>
                  {assets.map((t) => (
                    <option key={t}>{t}</option>
                  ))}
                </select>
              </label>
              {importButton}
            </div>
          )}
        </div>
        {/* data-label names each value when a row turns into a card on phones. */}
        <div className="table-wrap">
          <table className="data ops" aria-label="Operações">
            <thead>
              <tr>
                <th>
                  <span className="sr-only">Selecionar</span>
                </th>
                <th>Data</th>
                <th>Tipo</th>
                <th>Ativo</th>
                <th className="num">Qtd</th>
                <th className="num">Preço</th>
                <th className="num">Taxas</th>
                <th className="num">Total</th>
                {selectedWallet === null && <th>Carteira</th>}
                <th>
                  <span className="sr-only">Ações</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key}>
                  <td className="op-select">
                    {r.op && (
                      <input
                        type="checkbox"
                        aria-label={`Selecionar operação #${r.op.id}`}
                        checked={checked.includes(r.op.id)}
                        onChange={(e) => {
                          const id = r.op!.id
                          setChecked((c) => (e.target.checked ? [...c, id] : c.filter((x) => x !== id)))
                        }}
                      />
                    )}
                    {r.fi && (
                      <input
                        type="checkbox"
                        aria-label={`Selecionar ${r.asset}`}
                        checked={checkedFi.includes(r.fi.investment.id)}
                        onChange={(e) => {
                          const id = r.fi!.investment.id
                          setCheckedFi((c) => (e.target.checked ? [...c, id] : c.filter((x) => x !== id)))
                        }}
                      />
                    )}
                    {r.td && (
                      <input
                        type="checkbox"
                        aria-label={`Selecionar ${r.asset}`}
                        checked={checkedTd.includes(r.td.purchase.id)}
                        onChange={(e) => {
                          const id = r.td!.purchase.id
                          setCheckedTd((c) => (e.target.checked ? [...c, id] : c.filter((x) => x !== id)))
                        }}
                      />
                    )}
                  </td>
                  <td className="op-date">{brDate(r.date)}</td>
                  <td className="op-type">
                    <span className={`chip ${r.moneyIn ? 'buy' : 'sell'}`}>{r.type}</span>
                  </td>
                  <th scope="row" className="op-ticker">
                    {r.asset}
                    {r.tag && <span className="muted small-tag"> {r.tag}</span>}
                  </th>
                  <td className={`num op-qty${r.quantity ? '' : ' op-none'}`} data-label="Qtd">
                    {r.quantity ? quantity(r.quantity) : '—'}
                  </td>
                  <td className={`num op-price${r.price ? '' : ' op-none'}`} data-label="Preço">
                    {r.price ? brl(r.price) : '—'}
                  </td>
                  <td className={`num op-fees${r.fees ? '' : ' op-none'}`} data-label="Taxas">
                    {r.fees ? brl(r.fees) : '—'}
                  </td>
                  <td className="num op-total">{brl(r.total)}</td>
                  {selectedWallet === null && (
                    <td className="op-wallet" data-label="Carteira">
                      {walletName(r.walletId)}
                    </td>
                  )}
                  <td className="op-actions">
                    <div className="row-actions">
                      {r.op && (
                        <>
                          <button onClick={() => setEditing(r.op!)} aria-label={`Editar operação #${r.op.id}`}>
                            Editar
                          </button>
                          <button
                            className="danger"
                            onClick={() => confirmDelete(r.op!)}
                            disabled={remove.isPending}
                            aria-label={`Apagar operação #${r.op.id}`}
                          >
                            Apagar
                          </button>
                        </>
                      )}
                      {r.td?.saleId != null && (
                        <button
                          onClick={() => confirmUndoSale(r.td!.purchase, r.td!.saleId!)}
                          disabled={undoSale.isPending}
                          aria-label={`Desfazer venda de ${r.asset}`}
                        >
                          Desfazer
                        </button>
                      )}
                      {r.td && !r.td.sale && (
                        <button onClick={() => setEditingTd(r.td!.purchase.id)} aria-label={`Editar ${r.asset}`}>
                          Editar
                        </button>
                      )}
                      {r.td && !r.td.sale && (
                        <button
                          className="danger"
                          onClick={() => confirmDeleteTd(r.td!.purchase)}
                          disabled={removeTd.isPending}
                          aria-label={`Apagar ${r.asset}`}
                        >
                          Apagar
                        </button>
                      )}
                      {r.fi &&
                        (r.fi.redemption ? (
                          <button
                            onClick={() => setRedeemingFi(r.fi!.investment.id)}
                            aria-label={`Resgates de ${r.asset}`}
                          >
                            Resgates…
                          </button>
                        ) : (
                          <>
                            <button onClick={() => setEditingFi(r.fi!.investment.id)} aria-label={`Editar ${r.asset}`}>
                              Editar
                            </button>
                            <button
                              className="danger"
                              onClick={() => deleteFi.ask(r.fi!.investment)}
                              disabled={deleteFi.remove.isPending}
                              aria-label={`Apagar ${r.asset}`}
                            >
                              Apagar
                            </button>
                          </>
                        ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <StockEvents />
      {importDialog}
      {editing && <OperationForm key={editing.id} operation={editing} onClose={() => setEditing(null)} />}
      {fiEditing && (
        <Modal title={`Editar ${fiEditing.name}`} onClose={() => setEditingFi(null)}>
          <FixedIncomeForm key={fiEditing.id} investment={fiEditing} onClose={() => setEditingFi(null)} />
        </Modal>
      )}
      {tdEditing && (
        <Modal title={`Editar ${tdEditing.label}`} onClose={() => setEditingTd(null)}>
          <TreasuryForm key={tdEditing.id} purchase={tdEditing} onClose={() => setEditingTd(null)} />
        </Modal>
      )}
      {fiRedeeming && <InvestmentDialog investment={fiRedeeming} onClose={() => setRedeemingFi(null)} />}
    </div>
  )
}
