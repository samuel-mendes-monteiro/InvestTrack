import { useState, type FormEvent } from 'react'
import { useCreateWallet, useDeleteWallet, useUpdateWallet, useWallets, type Wallet } from '../api/queries'
import { Modal } from '../components/Modal'
import { useConfirm } from '../components/useConfirm'
import { brDecimal, parseDecimal } from '../format'
import { usePrivateFormat } from '../privacy'
import { deadlineText } from './progress'
import { selectWallet, useSelectedWallet } from './selection'

type Fields = { name: string; amount: string; month: string }
const EMPTY: Fields = { name: '', amount: '', month: '' }

const fieldsOf = (w: Wallet): Fields => ({
  name: w.name,
  amount: w.goal_amount == null ? '' : brDecimal(w.goal_amount),
  month: w.goal_month?.slice(0, 7) ?? '', // "2030-12-01" -> the "2030-12" a month input takes
})

/** List, create, rename, set the goal of and delete wallets. */
export function ManageWalletsDialog({ initialId, onClose }: { initialId?: number; onClose: () => void }) {
  const { brl } = usePrivateFormat()
  const wallets = useWallets()
  const create = useCreateWallet()
  const update = useUpdateWallet()
  const remove = useDeleteWallet()
  const confirm = useConfirm()
  const selected = useSelectedWallet()

  // null: the form creates; an id: it edits that wallet.
  const [editing, setEditing] = useState<number | null>(initialId ?? null)
  const [fields, setFields] = useState<Fields | null>(null) // null until typed in: shows the edited wallet's values
  const [invalid, setInvalid] = useState<string | null>(null)

  const list = wallets.data ?? []
  const target = list.find((w) => w.id === editing)
  const shown = fields ?? (target ? fieldsOf(target) : EMPTY)
  const mutation = editing === null ? create : update
  const error = invalid ?? (mutation.isError ? mutation.error.message : remove.isError ? remove.error.message : null)

  const set = (key: keyof Fields) => (e: { target: { value: string } }) => {
    setFields({ ...shown, [key]: e.target.value })
    setInvalid(null)
  }

  function startEditing(id: number | null) {
    setEditing(id)
    setFields(null)
    setInvalid(null)
    create.reset()
    update.reset()
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    let goalAmount: string | null = null
    try {
      goalAmount = shown.amount.trim() ? parseDecimal(shown.amount) : null
    } catch (err) {
      setInvalid((err as Error).message + '.')
      return
    }
    // A goal needs both; the API says so when only one is filled.
    const body = { name: shown.name.trim(), goal_amount: goalAmount, goal_month: shown.month ? `${shown.month}-01` : null }
    try {
      if (editing === null) await create.mutateAsync(body)
      else await update.mutateAsync({ id: editing, body })
      startEditing(null)
    } catch {
      // Shown from mutation.error under the form.
    }
  }

  async function askDelete(w: Wallet) {
    const yes = await confirm({
      title: 'Apagar carteira',
      message: 'Tudo desta carteira (operações, renda fixa e proventos) vai para a Geral.',
    })
    if (!yes) return
    try {
      await remove.mutateAsync(w.id)
    } catch {
      return // shown from remove.error
    }
    if (selected === w.id) selectWallet(null)
    if (editing === w.id) startEditing(null)
  }

  return (
    <Modal title="Carteiras" onClose={onClose}>
      <div className="stack">
        {wallets.isError && (
          <p className="alert error" role="alert">
            {wallets.error.message}
          </p>
        )}
        {list.length > 0 && (
          <ul className="wallet-manage-list">
            {list.map((w) => (
              <li key={w.id}>
                <div>
                  <strong>{w.name}</strong>
                  <div className="muted small">
                    {w.goal_amount == null ? 'sem meta' : `${brl(w.goal_amount)} ${deadlineText(w)?.replace(/ \(.*\)$/, '') ?? ''}`}
                  </div>
                </div>
                <div className="actions">
                  <button onClick={() => startEditing(w.id)} aria-label={`Editar ${w.name}`}>
                    Editar
                  </button>
                  <button className="danger" onClick={() => askDelete(w)} aria-label={`Apagar ${w.name}`}>
                    Apagar
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        <form onSubmit={submit} className="stack" aria-label={editing === null ? 'Nova carteira' : 'Editar carteira'}>
          <h3>{editing === null ? 'Nova carteira' : 'Editar carteira'}</h3>
          <label>
            Nome
            <input value={shown.name} onChange={set('name')} placeholder="Ex.: Aposentadoria" maxLength={40} />
          </label>
          <div className="grid2">
            <label>
              Meta (R$)
              <input inputMode="decimal" value={shown.amount} onChange={set('amount')} placeholder="Ex.: 100.000,00" />
            </label>
            <label>
              Mês da meta
              <input type="month" value={shown.month} onChange={set('month')} />
            </label>
          </div>
          <small className="muted">A meta é opcional: sem ela a carteira só separa os investimentos.</small>
          {error && (
            <p className="alert error" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            {editing !== null && (
              <button type="button" className="push-left" onClick={() => startEditing(null)}>
                Cancelar edição
              </button>
            )}
            <button type="button" onClick={onClose}>
              Fechar
            </button>
            <button type="submit" className="primary" disabled={mutation.isPending}>
              {editing === null ? 'Criar carteira' : 'Salvar'}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  )
}
