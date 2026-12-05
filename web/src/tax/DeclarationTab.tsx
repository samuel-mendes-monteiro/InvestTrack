import { useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useDeclaration, useFixedIncome, useTaxSettings, type Declaration, type Schemas } from '../api/queries'
import { brl as exactBrl, formatCnpj, isZero, plainBrl, quantity as exactQuantity } from '../format'
import { usePrivateFormat } from '../privacy'
import { CnpjDialog, type CnpjTarget } from './CnpjDialog'
import { CopyButton } from './CopyButton'
import {
  ASSET_CODES,
  BROKER_NOTE,
  codesBanner,
  declarationWarning,
  discriminacao,
  INCOME_LINES,
  MONTH_ABBR,
  MONTH_NAMES,
  previewBanner,
  SPLIT_NOTE,
  TAX_FOOTER,
} from './labels'

type Brl = (value: string | null | undefined) => string
type IncomeLine = Schemas['IncomeLineOut']

/**
 * The annual IRPF declaration, laid out as the Receita's program asks it:
 * the user copies field by field. Every value has its copy button, and a
 * missing CNPJ can be typed right where it is missing.
 */
export function DeclarationTab({ year, onEditOpening }: { year: number; onEditOpening: () => void }) {
  const declaration = useDeclaration(year)
  const settings = useTaxSettings()
  // Every investment, by id: MISSING_CNPJ also names those redeemed within the
  // year, which have no Bens e Direitos item to take the name from.
  const allFixedIncome = useFixedIncome({ all: true }) // every wallet's, like the tax
  const [editing, setEditing] = useState<CnpjTarget | null>(null)
  const data = declaration.data

  if (declaration.isError) {
    return (
      <p className="alert error" role="alert">
        {declaration.error.message}
      </p>
    )
  }
  if (!data) return <p className="muted">Carregando declaração…</p>

  const fixedNames = Object.fromEntries([...data.fixed_income, ...(allFixedIncome.data ?? [])].map((f) => [f.id, f.name]))
  const startMonth = settings.data?.start_month ?? null

  return (
    <>
      {data.partial && <p className="alert warning">{previewBanner(data.end)}</p>}
      <p className="alert">{codesBanner(data.codes_year)}</p>
      {data.warnings.length > 0 && (
        <section className="card" aria-label="Avisos da declaração">
          <ul className="notes decl-warnings">
            {data.warnings.map((w, i) => (
              <li key={`${w.code}-${w.monthly_warning ?? ''}-${i}`}>
                {declarationWarning(w, fixedNames, startMonth)}
                {w.code === 'BONUS_COST_MISSING' && (
                  <>
                    {' '}
                    <Link to="/operacoes">Abrir Operações</Link>
                  </>
                )}
                {w.code === 'BEFORE_START' && (
                  <>
                    {' '}
                    <button className="link" onClick={onEditOpening}>
                      {startMonth == null ? 'Informar o início e os prejuízos' : 'Alterar o início do cálculo'}
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <BensSection data={data} onEdit={setEditing} />
      <IncomeSection
        title="Rendimentos Isentos e Não Tributáveis"
        lines={data.isentos}
        year={data.year}
        onEdit={setEditing}
      />
      <IncomeSection
        title="Rendimentos Sujeitos à Tributação Exclusiva/Definitiva"
        lines={data.exclusiva}
        year={data.year}
        onEdit={setEditing}
      />
      <VariableIncomeSection data={data} onEditOpening={onEditOpening} />
      {editing && <CnpjDialog target={editing} onClose={() => setEditing(null)} />}
    </>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section className="card decl-section" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {children}
    </section>
  )
}

/** The CNPJ of an item: shown with its copy button, or "não encontrado" with a way to type it. */
function Cnpj({ target, subject, onEdit }: { target: CnpjTarget; subject: string; onEdit: (t: CnpjTarget) => void }) {
  if (!target.cnpj) {
    return (
      <span className="decl-cnpj">
        CNPJ não encontrado —{' '}
        <button className="link" onClick={() => onEdit(target)} aria-label={`Informar CNPJ de ${subject}`}>
          informar
        </button>
      </span>
    )
  }
  const cnpj = formatCnpj(target.cnpj)
  return (
    <span className="decl-cnpj">
      CNPJ {cnpj} <CopyButton text={cnpj} label={`CNPJ de ${subject}`} compact />
      <button className="link" onClick={() => onEdit(target)} aria-label={`Editar CNPJ de ${subject}`}>
        editar
      </button>
    </span>
  )
}

/** A value of the declaration: shown privately, copied as typed in the program. */
function Field({ label, shown, copy, copyLabel }: { label: string; shown: string; copy: string; copyLabel: string }) {
  return (
    <div className="decl-field">
      <span className="decl-label">{label}</span>
      <span className="decl-value">{shown}</span>
      <CopyButton text={copy} label={copyLabel} />
    </div>
  )
}

function BensSection({ data, onEdit }: { data: Declaration; onEdit: (t: CnpjTarget) => void }) {
  const fmt = usePrivateFormat()
  const before = `31/12/${data.year - 1}`
  const now = `31/12/${data.year}`
  const count = data.assets.length + data.fixed_income.length

  return (
    <Section title={`Bens e Direitos (${count})`}>
      {count === 0 && <p className="muted">Nenhum bem em {before} nem em {now}.</p>}
      {count > 0 && <p className="muted decl-note">{BROKER_NOTE}</p>}
      <div className="decl-items">
        {data.assets.map((a) => {
          const code = `${a.group}-${a.code}`
          return (
            <article key={a.ticker} className="decl-item" aria-label={`${code} ${a.ticker}`}>
              <header className="decl-item-head">
                <strong>{code}</strong> <span className="muted">{ASSET_CODES[code] ?? ''}</span> · <strong>{a.ticker}</strong>
                <Cnpj target={{ kind: 'ticker', ticker: a.ticker, cnpj: a.cnpj, corrected: a.cnpj_corrected }} subject={a.ticker} onEdit={onEdit} />
              </header>
              <Field
                label="Discriminação"
                shown={discriminacao(a, data.year, fmt)}
                copy={discriminacao(a, data.year, { brl: exactBrl, quantity: exactQuantity })}
                copyLabel={`discriminação de ${a.ticker}`}
              />
              <div className="decl-values">
                <Field label={before} shown={fmt.brl(a.cost_before)} copy={plainBrl(a.cost_before)} copyLabel={`${before} de ${a.ticker}`} />
                <Field label={now} shown={fmt.brl(a.cost)} copy={plainBrl(a.cost)} copyLabel={`${now} de ${a.ticker}`} />
              </div>
            </article>
          )
        })}
        {data.fixed_income.map((f) => {
          const code = `${f.group}-${f.code}`
          return (
            <article key={f.id} className="decl-item" aria-label={`${code} ${f.name}`}>
              <header className="decl-item-head">
                <strong>{code}</strong> <span className="muted">{ASSET_CODES[code] ?? ''}</span> · <strong>{f.name}</strong>
                <Cnpj target={{ kind: 'fixed', ids: [f.id], name: f.name, cnpj: f.cnpj }} subject={f.name} onEdit={onEdit} />
              </header>
              <Field label="Discriminação" shown={`${f.name}.`} copy={`${f.name}.`} copyLabel={`discriminação de ${f.name}`} />
              <div className="decl-values">
                <Field label={before} shown={fmt.brl(f.value_before)} copy={plainBrl(f.value_before)} copyLabel={`${before} de ${f.name}`} />
                <Field label={now} shown={fmt.brl(f.value)} copy={plainBrl(f.value)} copyLabel={`${now} de ${f.name}`} />
              </div>
              {f.estimated && <p className="muted decl-note">IPCA+: valor estimado com o último IPCA publicado.</p>}
            </article>
          )
        })}
      </div>
    </Section>
  )
}

/**
 * Who to ask a missing CNPJ for: the ticker of a B3 income, or the
 * fixed-income investments whose redemptions make up the line (the bank's
 * CNPJ goes on each). Line 20 has no paying source.
 */
function cnpjTarget(line: IncomeLine): CnpjTarget | null {
  if (line.tickers.length > 0) return { kind: 'ticker', ticker: line.tickers[0], cnpj: line.cnpj, corrected: line.cnpj_corrected }
  if (line.fixed_income_ids.length > 0) return { kind: 'fixed', ids: line.fixed_income_ids, name: line.name ?? 'renda fixa', cnpj: line.cnpj }
  return null
}

function IncomeSection({
  title,
  lines,
  year,
  onEdit,
}: {
  title: string
  lines: IncomeLine[]
  year: number
  onEdit: (t: CnpjTarget) => void
}) {
  const { brl } = usePrivateFormat()
  return (
    <Section title={title}>
      {lines.length === 0 ? (
        <p className="muted">Nenhum rendimento em {year}.</p>
      ) : (
        <div className="table-wrap">
          <table className="data" aria-label={title}>
            <thead>
              <tr>
                <th>Linha</th>
                <th>Fonte pagadora</th>
                <th>CNPJ</th>
                <th className="num">Valor</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => {
                const source = line.name ?? line.tickers.join(', ')
                const subject = line.tickers.length > 0 ? line.tickers.join(', ') : (line.name ?? '')
                const target = cnpjTarget(line)
                return (
                  <tr key={`${line.line}-${line.cnpj ?? ''}-${line.tickers.join()}-${line.name ?? ''}`}>
                    <td>
                      <strong>{line.line}</strong> <span className="muted">{INCOME_LINES[line.line] ?? ''}</span>
                    </td>
                    <td>
                      {source || '—'}
                      {line.name && line.tickers.length > 0 && <span className="muted"> ({line.tickers.join(', ')})</span>}
                    </td>
                    <td>{target ? <Cnpj target={target} subject={subject} onEdit={onEdit} /> : line.cnpj ? formatCnpj(line.cnpj) : '—'}</td>
                    <td className="num">
                      {brl(line.amount)} <CopyButton text={plainBrl(line.amount)} label={`linha ${line.line} de ${subject || 'todas as fontes'}`} compact />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}

/** One cell of Renda Variável: the value and its copy button, or a dash when there is nothing to type. */
function Cell({ value, label, brl }: { value: string | null; label: string; brl: Brl }) {
  if (value == null || isZero(value)) return <td className="num muted">—</td>
  return (
    <td className="num">
      {brl(value)} <CopyButton text={plainBrl(value)} label={label} compact />
    </td>
  )
}

function VariableIncomeSection({ data, onEditOpening }: { data: Declaration; onEditOpening: () => void }) {
  const { brl } = usePrivateFormat()
  const first = data.variable_income.find((r) => r.calculated)
  const firstName = first ? `${MONTH_NAMES[Number(first.month.slice(5, 7)) - 1]} de ${data.year}` : ''

  return (
    <Section title="Renda Variável">
      {first && (
        <p className="decl-loss">
          Prejuízo até o mês anterior a {firstName}: Comum {brl(first.comum_loss_before)}{' '}
          <CopyButton text={plainBrl(first.comum_loss_before)} label={`prejuízo Comum até ${firstName}`} compact /> · FII{' '}
          {brl(first.fii_loss_before)} <CopyButton text={plainBrl(first.fii_loss_before)} label={`prejuízo FII até ${firstName}`} compact />
        </p>
      )}
      <div className="table-wrap">
        <table className="data" aria-label="Renda Variável por mês">
          <thead>
            <tr>
              <th>Mês</th>
              <th className="num">Comum</th>
              <th className="num">FII</th>
              <th className="num">IR fonte Comum</th>
              <th className="num">IR fonte FII</th>
              <th className="num">Imposto pago Comum</th>
              <th className="num">Imposto pago FII</th>
            </tr>
          </thead>
          <tbody>
            {data.variable_income.map((r) => {
              const abbr = MONTH_ABBR[Number(r.month.slice(5, 7)) - 1]
              const name = `${abbr}/${data.year}`
              return (
                <tr key={r.month}>
                  <th scope="row">{abbr}</th>
                  {r.calculated ? (
                    <>
                      <Cell value={r.comum_result} label={`resultado Comum de ${name}`} brl={brl} />
                      <Cell value={r.fii_result} label={`resultado FII de ${name}`} brl={brl} />
                      <Cell value={r.comum_irrf} label={`IR fonte Comum de ${name}`} brl={brl} />
                      <Cell value={r.fii_irrf} label={`IR fonte FII de ${name}`} brl={brl} />
                      <Cell value={r.comum_paid} label={`imposto pago Comum de ${name}`} brl={brl} />
                      <Cell value={r.fii_paid} label={`imposto pago FII de ${name}`} brl={brl} />
                    </>
                  ) : r.month > data.end ? (
                    // A preview's months still to come.
                    <td colSpan={6} className="muted">
                      —
                    </td>
                  ) : (
                    <td colSpan={6}>
                      <button className="link" onClick={onEditOpening}>
                        antes do início do cálculo
                      </button>
                    </td>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="chart-note">{SPLIT_NOTE}</p>
      <p className="chart-note">{TAX_FOOTER}</p>
    </Section>
  )
}
