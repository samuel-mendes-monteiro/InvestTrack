import { useState, type FormEvent } from 'react'
import { useClearCnpj, useSetCnpj, useSetIssuerCnpj } from '../api/queries'
import { Modal } from '../components/Modal'
import { formatCnpj } from '../format'

/**
 * Whose CNPJ: a ticker's (the company or fund), or the bank of one or more
 * fixed-income investments (an income line may add up several redeemed there).
 */
export type CnpjTarget =
  | { kind: 'ticker'; ticker: string; cnpj: string | null; corrected: boolean }
  | { kind: 'fixed'; ids: number[]; name: string; cnpj: string | null }

// "33.000.167/0001-01": the longest way to type a CNPJ, masked.
const MAX_LENGTH = 18

/**
 * Type or correct a CNPJ, masked or plain, digits or the new letters. The
 * API checks it and says why it's wrong; nothing is checked twice here.
 */
export function CnpjDialog({ target, onClose }: { target: CnpjTarget; onClose: () => void }) {
  const [text, setText] = useState(target.cnpj ? formatCnpj(target.cnpj) : '')
  const setTicker = useSetCnpj()
  const clearTicker = useClearCnpj()
  const setIssuer = useSetIssuerCnpj()
  const subject = target.kind === 'ticker' ? target.ticker : target.name
  const pending = setTicker.isPending || clearTicker.isPending || setIssuer.isPending
  const failed = [setTicker, clearTicker, setIssuer].find((m) => m.isError)?.error
  // A ticker's CNPJ from B3 has no correction to delete; a bank's is always the user's.
  const clearable = target.kind === 'ticker' ? target.corrected : target.cnpj != null

  /** The same bank CNPJ on every investment of the line; the first error stays on screen. */
  async function setBank(ids: number[], cnpj: string | null) {
    try {
      for (const id of ids) await setIssuer.mutateAsync({ id, cnpj })
      onClose()
    } catch {
      // setIssuer.error shows it
    }
  }

  function save(event: FormEvent) {
    event.preventDefault()
    const cnpj = text.trim()
    if (target.kind === 'ticker') setTicker.mutate({ ticker: target.ticker, cnpj }, { onSuccess: onClose })
    else void setBank(target.ids, cnpj || null)
  }

  function clear() {
    if (target.kind === 'ticker') clearTicker.mutate(target.ticker, { onSuccess: onClose })
    else void setBank(target.ids, null)
  }

  return (
    <Modal title={`CNPJ de ${subject}`} onClose={onClose}>
      <form onSubmit={save} className="stack">
        <p className="muted">
          {target.kind === 'ticker'
            ? 'Está no informe de rendimentos da corretora ou no site de relações com investidores. Para fundos, a B3 não informa o CNPJ.'
            : 'O CNPJ do banco emissor está no informe de rendimentos do banco ou da corretora.'}
        </p>
        <label>
          CNPJ
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={MAX_LENGTH} placeholder="00.000.000/0000-00" autoComplete="off" />
        </label>
        {failed && (
          <p className="alert error" role="alert">
            {failed.message}
          </p>
        )}
        <div className="actions">
          {clearable && (
            <button type="button" className="push-left" onClick={clear} disabled={pending}>
              {target.kind === 'ticker' ? 'Apagar correção' : 'Apagar'}
            </button>
          )}
          <button type="button" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" className="primary" disabled={pending || (target.kind === 'ticker' && !text.trim())}>
            Salvar
          </button>
        </div>
      </form>
    </Modal>
  )
}
