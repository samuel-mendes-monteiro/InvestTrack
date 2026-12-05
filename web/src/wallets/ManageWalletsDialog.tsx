import { useState, type FormEvent } from 'react'
import { useCreateWallet, useDeleteWallet, useUpdateWallet, useWallets, type Wallet } from '../api/queries'
import { PlusIcon } from '../components/Icons'
import { Modal } from '../components/Modal'
import { useConfirm } from '../components/useConfirm'
import { brDecimal, parseDecimal, todayIso } from '../format'
import { usePrivateFormat } from '../privacy'
import { deadlineText } from './progress'
import { selectWallet, useSelectedWallet } from './selection'

// The deadline as two selects, not <input type="month">: Safari and Firefox
// draw that one as a bare text box, and Chrome's empty one reads "---------- ----".
type Fields = { name: string; amount: string; month: string; year: string }
const EMPTY: Fields = { name: '', amount: '', month: '', year: '' }

const MONTH_NAMES = [
  'janeiro',
  'fevereiro',
  'março',
  'abril',
  'maio',
  'junho',
  'julho',
  'agosto',
  'setembro',
  'outubro',
  'novembro',
  'dezembro',
]

const fieldsOf = (w: Wallet): Fields => ({
  name: w.name,
  amount: w.goal_amount == null ? '' : brDecimal(w.goal_amount),
  month: w.goal_month?.slice(5, 7) ?? '', // "2030-12-01" -> "12"
  year: w.goal_month?.slice(0, 4) ?? '',
})

/** This year and the next 50, plus the one already saved if it falls outside. */
function yearChoices(saved: string): string[] {
  const first = Number(todayIso().slice(0, 4))
  const years = Array.from({ length: 51 }, (_, i) => String(first + i))
  return saved && !years.includes(saved) ? [saved, ...years] : years
}

/**
 * List, create, rename, set the goal of and delete wallets: two views in one
 * dialog, the list first and a form for one wallet at a time.
 */
export function ManageWalletsDialog({ initialId, onClose }: { initialId?: number; onClose: () => void }) {
  const { brl } = usePrivateFormat()
  const wallets = useWallets()
  const create = useCreateWallet()
  const update = useUpdateWallet()
  const remove = useDeleteWallet()
  const confirm = useConfirm()
  const selected = useSelectedWallet()

  // The form is open (from Nova carteira or Editar); null: it creates, an id: it edits that wallet.
  const [formOpen, setFormOpen] = useState(initialId != null)
  const [editing, setEditing] = useState<number | null>(initialId ?? null)
  const [fields, setFields] = useState<Fields | null>(null) // null until typed in: shows the edited wallet's values
  const [invalid, setInvalid] = useState<string | null>(null)

  const list = wallets.data ?? []
  const target = list.find((w) => w.id === editing)
  const shown = fields ?? (target ? fieldsOf(target) : EMPTY)
  const mutation = editing === null ? create : update
  const error = invalid ?? (mutation.isError ? mutation.error.message : remove.isError ? remove.error.message : null)
  // With no wallet yet there is nothing to list: straight to the form.
  const empty = wallets.isSuccess && list.length === 0
  const showForm = formOpen || empty

  const set = (key: keyof Fields) => (e: { target: { value: string } }) => {
    setFields({ ...shown, [key]: e.target.value })
    setInvalid(null)
  }

  function openForm(id: number | null) {
    setFormOpen(true)
    setEditing(id)
    setFields(null)
    setInvalid(null)
    create.reset()
    update.reset()
  }

  function backToList() {
    openForm(null)
    setFormOpen(false)
    remove.reset()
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
    if (!shown.month !== !shown.year) {
      setInvalid('Escolha o mês e o ano do prazo.')
      return
    }
    // A goal needs both amount and deadline; the API says so when only one is filled.
    const goalMonth = shown.month && shown.year ? `${shown.year}-${shown.month}-01` : null
    const body = { name: shown.name.trim(), goal_amount: goalAmount, goal_month: goalMonth }
    try {
      if (editing === null) await create.mutateAsync(body)
      else await update.mutateAsync({ id: editing, body })
      backToList()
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
    if (editing === w.id) backToList()
  }

  const goalText = (w: Wallet) =>
    w.goal_amount == null ? 'Sem meta' : `Meta de ${brl(w.goal_amount)} ${deadlineText(w)?.replace(/ \(.*\)$/, '') ?? ''}`

  if (!showForm) {
    return (
      <Modal title="Carteiras" onClose={onClose}>
        <div className="stack">
          <p className="muted small">
            Separe os investimentos por objetivo. O que não está em nenhuma carteira fica só na Geral.
          </p>
          {wallets.isError && (
            <p className="alert error" role="alert">
              {wallets.error.message}
            </p>
          )}
          {remove.isError && (
            <p className="alert error" role="alert">
              {remove.error.message}
            </p>
          )}
          <ul className="wallet-manage-list">
            {list.map((w) => (
              <li key={w.id}>
                <div className="wallet-manage-text">
                  <span className="wallet-manage-name">{w.name}</span>
                  <span className="muted">{goalText(w)}</span>
                </div>
                <button className="link" onClick={() => openForm(w.id)} aria-label={`Editar ${w.name}`}>
                  Editar
                </button>
                <button className="link danger" onClick={() => askDelete(w)} aria-label={`Apagar ${w.name}`}>
                  Apagar
                </button>
              </li>
            ))}
          </ul>
          <div className="actions">
            <button type="button" onClick={onClose}>
              Fechar
            </button>
            <button type="button" className="primary" onClick={() => openForm(null)}>
              <PlusIcon /> Nova carteira
            </button>
          </div>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title={editing === null ? 'Nova carteira' : 'Editar carteira'} onClose={onClose}>
      <form onSubmit={submit} className="stack wallet-form" aria-label={editing === null ? 'Nova carteira' : 'Editar carteira'}>
        <label>
          Nome
          <input value={shown.name} onChange={set('name')} placeholder="Ex.: Aposentadoria" maxLength={40} autoFocus />
        </label>
        <fieldset className="wallet-goal">
          <legend>Meta</legend>
          <p className="muted small">Opcional. Com uma meta, a Carteira mostra quanto falta e em quanto tempo.</p>
          <label>
            Meta (R$)
            <input inputMode="decimal" value={shown.amount} onChange={set('amount')} placeholder="Ex.: 100.000,00" />
          </label>
          <div className="wallet-deadline">
            <label>
              Mês
              <select value={shown.month} onChange={set('month')}>
                <option value="">—</option>
                {MONTH_NAMES.map((m, i) => (
                  <option key={m} value={String(i + 1).padStart(2, '0')}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Ano
              <select value={shown.year} onChange={set('year')}>
                <option value="">—</option>
                {yearChoices(shown.year).map((y) => (
                  <option key={y}>{y}</option>
                ))}
              </select>
            </label>
          </div>
        </fieldset>
        {error && (
          <p className="alert error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          {target && (
            <button type="button" className="danger push-left" onClick={() => askDelete(target)}>
              Apagar carteira
            </button>
          )}
          {empty ? (
            <button type="button" onClick={onClose}>
              Fechar
            </button>
          ) : (
            <button type="button" onClick={backToList}>
              Voltar
            </button>
          )}
          <button type="submit" className="primary" disabled={mutation.isPending}>
            {editing === null ? 'Criar carteira' : 'Salvar'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
