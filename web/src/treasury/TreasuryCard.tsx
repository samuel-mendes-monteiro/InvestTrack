import { useState } from 'react'
import { Link } from 'react-router'
import { useDeleteTreasury, useTreasury, type TreasuryPurchase } from '../api/queries'
import { Modal } from '../components/Modal'
import { useConfirm } from '../components/useConfirm'
import { brDate, isZero, pct, quantity, sumDecimals, toneOf } from '../format'
import { usePrivateFormat } from '../privacy'
import { rateText } from './rate'
import { TreasuryForm } from './TreasuryForm'

/**
 * Tesouro Direto on the Carteira, under the fixed income: each purchase with
 * its values at the Tesouro's last buy-back price. The price's moves are on
 * the Tesouro page; new purchases come from the "Nova operação" button.
 */
export function TreasuryCard() {
  const { brl } = usePrivateFormat()
  const purchases = useTreasury()
  const remove = useDeleteTreasury()
  const confirm = useConfirm()
  // The id, not the object: the dialog must show the refetched purchase.
  const [editingId, setEditingId] = useState<number | null>(null)

  if (purchases.isPending) return null // the rest of the Carteira shows meanwhile
  if (purchases.isError) return <p className="alert error">{purchases.error.message}</p>

  const all = purchases.data
  if (!all.length) return null
  const active = all.filter((t) => t.status === 'ACTIVE')
  const editing = all.find((t) => t.id === editingId)
  // Unknown if any value is unknown: a partial sum shown as the total would be wrong.
  const total = (key: 'principal' | 'gross' | 'net') => {
    const values = active.map((t) => t[key])
    return values.every((v) => v != null) ? sumDecimals(values as string[]) : null
  }

  async function ask(t: TreasuryPurchase) {
    const message = `${t.label} comprado em ${brDate(t.start)}, com as vendas dele. Isso não pode ser desfeito.`
    if (await confirm({ title: 'Apagar compra?', message, confirmLabel: 'Apagar' })) remove.mutate(t.id)
  }

  return (
    <section className="card fixed-income" aria-labelledby="treasury-title">
      <div className="card-head">
        <h2 id="treasury-title">Tesouro Direto</h2>
        <Link to="/tesouro">Ver variações</Link>
      </div>
      {remove.isError && (
        <p className="alert error" role="alert">
          Não foi possível apagar: {remove.error.message}
        </p>
      )}
      {all.some((t) => t.as_of == null) && (
        <p className="alert warning">Aguardando os preços do Tesouro. Os valores aparecem sozinhos em instantes.</p>
      )}

      <dl className="fi-totals">
        <div>
          <dt>Aplicado</dt>
          <dd>{brl(total('principal'))}</dd>
        </div>
        <div>
          <dt>Valor bruto</dt>
          <dd>{brl(total('gross'))}</dd>
        </div>
        <div title="Se vendesse hoje ao Tesouro: já descontados custódia, IOF e IR.">
          <dt>Valor líquido</dt>
          <dd>{brl(total('net'))}</dd>
        </div>
      </dl>

      <div className="table-wrap">
        <table className="data treasury-table" aria-label="Títulos do Tesouro">
          <thead>
            <tr>
              <th>Título</th>
              <th className="num">Qtd.</th>
              <th className="num">Aplicado</th>
              <th className="num">Bruto</th>
              <th className="num">Líquido</th>
              <th className="num">Rent. bruta</th>
              <th>
                <span className="sr-only">Ações</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {all.map((t) => (
              <tr key={t.id}>
                <th scope="row">
                  {t.label}
                  {t.status !== 'ACTIVE' && <span className="chip">{t.status === 'SOLD' ? 'Vendido' : 'Vencido'}</span>}
                  <span className="cell-note">
                    {[brDate(t.start), rateText(t.kind, t.rate)].filter(Boolean).join(' · ')}
                  </span>
                </th>
                <td className="num">{quantity(t.held)}</td>
                <td className="num">{brl(t.principal)}</td>
                <td className="num">{brl(t.gross)}</td>
                <td className="num">
                  {brl(t.net)}
                  {t.custody != null && !isZero(t.custody) && (
                    <span className="cell-note">custódia {brl(t.custody)}</span>
                  )}
                </td>
                <td className={`num ${toneOf(t.gross_return) ?? ''}`}>{pct(t.gross_return)}</td>
                <td>
                  <div className="row-actions">
                    <button onClick={() => setEditingId(t.id)} aria-label={`Editar ${t.label}`}>
                      Editar
                    </button>
                    <button
                      className="danger"
                      onClick={() => ask(t)}
                      disabled={remove.isPending}
                      aria-label={`Apagar ${t.label}`}
                    >
                      Apagar
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        Pelo preço de recompra do último dia publicado pelo Tesouro. Custódia da B3 de 0,20% a.a. (o Tesouro Selic é
        isento até R$ 10 mil); IR e IOF como num CDB.
      </p>
      {editing && (
        <Modal title={`Editar ${editing.label}`} onClose={() => setEditingId(null)}>
          <TreasuryForm key={editing.id} purchase={editing} onClose={() => setEditingId(null)} />
        </Modal>
      )}
    </section>
  )
}
