import { useSetTaxClass, useTaxMonth, type Schemas, type TaxClass } from '../api/queries'
import { Modal } from '../components/Modal'
import { brDate, isZero, quantity, sumDecimals } from '../format'
import { usePrivateFormat } from '../privacy'
import { EXEMPTION_LIMIT, MONTH_NAMES, TAX_CLASSES } from './labels'

const GROUPS = { COMUM: 'Comum', FII: 'FII' } as const

/** Why a month's DARF is what it is: each sale, then each step of the calculation. */
export function TaxMonthDetail({ year, month, onClose }: { year: number; month: number; onClose: () => void }) {
  const { brl } = usePrivateFormat()
  const detail = useTaxMonth(year, month)
  const setClass = useSetTaxClass()

  return (
    <Modal title={`${MONTH_NAMES[month - 1]} de ${year}`} onClose={onClose} className="wide">
      {detail.isPending && <p className="muted">Carregando…</p>}
      {detail.isError && (
        <p className="alert error" role="alert">
          {detail.error.message}
        </p>
      )}
      {setClass.isError && (
        <p className="alert error" role="alert">
          Não foi possível corrigir o tipo: {setClass.error.message}
        </p>
      )}
      {detail.data && (
        <div className="stack">
          {detail.data.stock_exempt && !isZero(detail.data.stock_sales) && (
            <p className="muted">
              Vendas de ações no mês: {brl(detail.data.stock_sales)}, até {brl(EXEMPTION_LIMIT)}. O lucro com ações é isento.
            </p>
          )}
          <div className="table-wrap">
            <table className="data" aria-label="Vendas do mês">
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Ativo</th>
                  <th>Tipo</th>
                  <th>Grupo</th>
                  <th className="num">Qtd</th>
                  <th className="num">Venda</th>
                  <th className="num">Custo</th>
                  <th className="num">Taxas</th>
                  <th className="num">Resultado</th>
                </tr>
              </thead>
              <tbody>
                {detail.data.sales.map((s, n) => (
                  <tr key={`${s.ticker}-${s.date}-${n}`}>
                    <td>{brDate(s.date)}</td>
                    <td>{s.ticker}</td>
                    <td>
                      <select
                        aria-label={`Tipo de ${s.ticker}`}
                        value={s.tax_class}
                        disabled={setClass.isPending}
                        onChange={(e) =>
                          setClass.mutate({
                            ticker: s.ticker,
                            taxClass: e.target.value as TaxClass,
                          })
                        }
                      >
                        {(Object.keys(TAX_CLASSES) as TaxClass[]).map((c) => (
                          <option key={c} value={c}>
                            {TAX_CLASSES[c]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>{s.group ? GROUPS[s.group] : 'Retido na fonte'}</td>
                    <td className="num">{quantity(s.quantity)}</td>
                    <td className="num">{brl(s.sale_value)}</td>
                    <td className="num">{brl(s.cost)}</td>
                    <td className="num">{brl(s.fees)}</td>
                    <td className="num">{brl(s.result)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {detail.data.sales.some((s) => s.ticker.endsWith('11')) && (
            <p className="muted">
              Ativos com final 11 podem ser FII, ETF ou unit (como TAEE11 e SANB11), e cada um paga imposto de um jeito. Confira o tipo de cada um.
            </p>
          )}
          <div className="table-wrap">
            <table className="data" aria-label="Cálculo do mês">
              <thead>
                <tr>
                  <th>Grupo</th>
                  <th className="num">Resultado</th>
                  <th className="num">Prejuízo anterior</th>
                  <th className="num">Compensado</th>
                  <th className="num">Prejuízo restante</th>
                  <th className="num">Imposto</th>
                </tr>
              </thead>
              <tbody>
                {(['comum', 'fii'] as const).map((g) => (
                  <GroupRow key={g} name={g === 'comum' ? 'Comum' : 'FII'} group={detail.data[g]} />
                ))}
              </tbody>
            </table>
          </div>
          <dl className="summary">
            <Line label="Imposto do mês" value={brl(sumDecimals([detail.data.comum.tax, detail.data.fii.tax]))} />
            <Line label="IRRF (estimado)" value={`− ${brl(detail.data.irrf_used)}`} />
            {!isZero(detail.data.carried_in) && <Line label="Acumulado de meses anteriores" value={brl(detail.data.carried_in)} />}
            <Line label="DARF a pagar (Código 6015)" value={brl(detail.data.darf)} strong />
            {!isZero(detail.data.carried_out) && <Line label="Acumula para o mês seguinte" value={brl(detail.data.carried_out)} />}
          </dl>
        </div>
      )}
      <div className="actions">
        <button type="button" onClick={onClose}>
          Fechar
        </button>
      </div>
    </Modal>
  )
}

function GroupRow({ name, group }: { name: string; group: Schemas['TaxGroupOut'] }) {
  const { brl } = usePrivateFormat()
  return (
    <tr>
      <td>{name}</td>
      <td className="num">{brl(group.result)}</td>
      <td className="num">{brl(group.loss_before)}</td>
      <td className="num">{brl(group.loss_used)}</td>
      <td className="num">{brl(group.loss_after)}</td>
      <td className="num">{brl(group.tax)}</td>
    </tr>
  )
}

function Line({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={strong ? 'summary-line strong' : 'summary-line'}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}
