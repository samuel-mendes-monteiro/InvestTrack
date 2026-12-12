import { useState } from 'react'
import { useDeleteTreasury, type TreasuryPurchase } from '../api/queries'
import { Modal } from '../components/Modal'
import { useConfirm } from '../components/useConfirm'
import { brDate } from '../format'
import { TreasuryForm } from './TreasuryForm'

/**
 * Editar and Apagar for Tesouro purchases, the same on the Carteira's card
 * and on the Tesouro page: `buttons(t)` for a row, `error` and `dialog` to
 * place once in the page.
 */
export function usePurchaseActions(purchases: TreasuryPurchase[]) {
  const remove = useDeleteTreasury()
  const confirm = useConfirm()
  // The id, not the object: the dialog must show the refetched purchase.
  const [editingId, setEditingId] = useState<number | null>(null)
  const editing = purchases.find((t) => t.id === editingId)

  async function ask(t: TreasuryPurchase) {
    const message = `${t.label} comprado em ${brDate(t.start)}, com as vendas dele. Isso não pode ser desfeito.`
    if (await confirm({ title: 'Apagar compra?', message, confirmLabel: 'Apagar' })) remove.mutate(t.id)
  }

  return {
    buttons: (t: TreasuryPurchase) => (
      <div className="row-actions">
        <button onClick={() => setEditingId(t.id)} aria-label={`Editar ${t.label}`}>
          Editar
        </button>
        <button className="danger" onClick={() => ask(t)} disabled={remove.isPending} aria-label={`Apagar ${t.label}`}>
          Apagar
        </button>
      </div>
    ),
    error: remove.isError && (
      <p className="alert error" role="alert">
        Não foi possível apagar: {remove.error.message}
      </p>
    ),
    dialog: editing && (
      <Modal title={`Editar ${editing.label}`} onClose={() => setEditingId(null)}>
        <TreasuryForm key={editing.id} purchase={editing} onClose={() => setEditingId(null)} />
      </Modal>
    ),
  }
}
