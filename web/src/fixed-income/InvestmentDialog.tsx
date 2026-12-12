import { useDeletePartialRedemption, useMoveFixedIncome, useRedeem, type FixedIncome } from '../api/queries'
import { Modal } from '../components/Modal'
import { brDate, brl, sumDecimals } from '../format'
import { FI_STATUS } from '../labels'
import { MoveSelect } from '../wallets/MoveSelect'
import { useWalletName } from '../wallets/useWalletName'
import { rateLabel } from './rate'
import { RedemptionForm } from './RedemptionForm'

/**
 * The money taken out of one investment: its partial redemptions, the
 * RedemptionForm for a new one (or the total one), and undoing a total
 * redemption (deleting the investment is in the edit form). Reads `investment` from the list, so after each change the
 * refetched list re-renders this dialog with the new numbers.
 */
export function InvestmentDialog({ investment: f, onClose }: { investment: FixedIncome; onClose: () => void }) {
  const deletePartial = useDeletePartialRedemption()
  const redeem = useRedeem()
  const move = useMoveFixedIncome()
  const walletName = useWalletName()

  const mutations = [deletePartial, redeem, move]
  const busy = mutations.some((m) => m.isPending)
  const error = mutations.find((m) => m.isError)?.error?.message ?? null
  const active = f.status === 'ACTIVE'

  function reset() {
    mutations.forEach((m) => m.reset()) // one error at a time: the last action's
  }


  return (
    <Modal title={`${f.name} · ${rateLabel(f)}`} onClose={onClose}>
      <div className="stack">
        <p className="muted">
          {f.product} aplicado em {brDate(f.start)}, vence em {brDate(f.maturity)} · {FI_STATUS[f.status]}
          {f.redeemed_on && ` em ${brDate(f.redeemed_on)}`}
        </p>

        {error && (
          <p className="alert error" role="alert">
            {error}
          </p>
        )}

        {f.partial_redemptions.length > 0 && (
          <section>
            <h3>Resgates parciais</h3>
            <table className="data" aria-label="Resgates parciais">
              <thead>
                <tr>
                  <th>Data</th>
                  <th className="num">Bruto</th>
                  <th className="num">IOF + IR</th>
                  <th className="num">Líquido</th>
                  <th>
                    <span className="sr-only">Ações</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {f.partial_redemptions.map((p) => (
                  <tr key={p.id}>
                    <td>{brDate(p.date)}</td>
                    <td className="num">{brl(p.gross)}</td>
                    <td className="num">{p.ir == null || p.iof == null ? '—' : brl(sumDecimals([p.iof, p.ir]))}</td>
                    <td className="num">{brl(p.net)}</td>
                    <td>
                      <div className="row-actions">
                        <button
                          disabled={busy}
                          aria-label={`Apagar resgate parcial de ${brDate(p.date)}`}
                          onClick={() => {
                            reset()
                            deletePartial.mutate({ id: f.id, redemptionId: p.id })
                          }}
                        >
                          Apagar
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}

        <section>
          <h3>Resgatar</h3>
          {f.redeemed_on ? (
            <button
              disabled={busy}
              onClick={() => {
                reset()
                redeem.mutate({ id: f.id, day: null })
              }}
            >
              Desfazer o resgate de {brDate(f.redeemed_on)}
            </button>
          ) : active ? (
            <RedemptionForm investment={f} />
          ) : null}
        </section>

        <div className="actions">
          <span className="muted">Carteira: {walletName(f.wallet_id)}</span>
          <MoveSelect current={[f.wallet_id]} disabled={busy} onMove={(walletId) => move.mutate({ id: f.id, walletId })} />
          <button onClick={onClose}>Fechar</button>
        </div>
      </div>
    </Modal>
  )
}
