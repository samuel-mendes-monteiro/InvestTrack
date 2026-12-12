import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import type { Schemas } from '../api/queries'
import { toggleHideValues } from '../privacy'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { taxYear } from '../test/samples'
import { TaxPage } from './TaxPage'

const THIS_YEAR = new Date().getFullYear()
const LAST_YEAR = THIS_YEAR - 1

type Declaration = Schemas['DeclarationOut']

function asset(overrides: Partial<Schemas['AssetItemOut']> = {}): Schemas['AssetItemOut'] {
  return {
    ticker: 'PETR4',
    tax_class: 'STOCK',
    group: '03',
    code: '01',
    quantity_before: '100.00000000',
    cost_before: '3025.00',
    quantity: '200.00000000',
    avg_price: '30.25',
    cost: '6050.00',
    cnpj: '33000167000101',
    cnpj_corrected: false,
    name: 'PETROLEO BRASILEIRO S.A. PETROBRAS',
    ...overrides,
  }
}

function row(month: number, overrides: Partial<Schemas['VariableIncomeMonthOut']> = {}): Schemas['VariableIncomeMonthOut'] {
  return {
    month: `${THIS_YEAR}-${String(month).padStart(2, '0')}-01`,
    calculated: true,
    comum_result: '0.00',
    fii_result: '0.00',
    comum_irrf: '0.00',
    fii_irrf: '0.00',
    comum_paid: null,
    fii_paid: null,
    comum_loss_before: '0.00',
    fii_loss_before: '0.00',
    ...overrides,
  }
}

function declaration(overrides: Partial<Declaration> = {}): Declaration {
  return {
    year: THIS_YEAR,
    partial: false,
    end: `${THIS_YEAR}-12-31`,
    codes_year: 2026,
    assets: [asset()],
    fixed_income: [
      {
        id: 7,
        name: 'CDB Banco X',
        product: 'CDB',
        group: '04',
        code: '02',
        value_before: '1000.00',
        value: '1100.00',
        estimated: false,
        cnpj: null,
      },
    ],
    treasury: [],
    isentos: [{ line: '09', cnpj: '33000167000101', name: 'PETROBRAS', tickers: ['PETR4'], fixed_income_ids: [], treasury_ids: [], cnpj_corrected: false, amount: '45.12' }],
    exclusiva: [{ line: '10', cnpj: null, name: 'ITAUSA', tickers: ['ITSA4'], fixed_income_ids: [], treasury_ids: [], cnpj_corrected: false, amount: '18.08' }],
    variable_income: Array.from({ length: 12 }, (_, i) => row(i + 1)),
    warnings: [],
    ...overrides,
  }
}

function routes(body: Declaration = declaration(), extra = {}) {
  return fakeApi({
    'GET /tax/settings': { body: { start_month: `${THIS_YEAR}-01-01`, comum_loss: '0.00', fii_loss: '0.00' } },
    [`GET /tax/${THIS_YEAR}`]: { body: taxYear([], { year: THIS_YEAR, start_month: `${THIS_YEAR}-01-01` }) },
    [`GET /tax/${THIS_YEAR}/declaration`]: { body },
    ...extra,
  })
}

async function openTab() {
  const user = userEvent.setup()
  renderWithApp(<TaxPage />)
  await user.click(await screen.findByRole('tab', { name: 'Declaração anual' }))
  return user
}

afterEach(() => {
  // The privacy toggle lives outside React (and in localStorage): put it back.
  if (localStorage.getItem('investtrack.hideValues') === '1') toggleHideValues()
})

test('shows the four sections with an asset line ready to copy', async () => {
  routes()
  await openTab()

  for (const name of [/Bens e Direitos/, /Rendimentos Isentos/, /Tributação Exclusiva/, /Renda Variável/]) {
    expect(await screen.findByRole('heading', { name })).toBeInTheDocument()
  }
  const petr = screen.getByRole('article', { name: /PETR4/ })
  expect(petr).toHaveTextContent('03-01')
  expect(petr).toHaveTextContent('33.000.167/0001-01')
  expect(petr).toHaveTextContent('200 ações PETR4 — PETROLEO BRASILEIRO S.A. PETROBRAS. Custo médio R$ 30,25.')
  expect(petr).toHaveTextContent('R$ 3.025,00')
  expect(petr).toHaveTextContent('R$ 6.050,00')
  expect(screen.getByRole('heading', { name: /Rendimentos Isentos/ }).closest('section')).toHaveTextContent('R$ 45,12')
})

test('copies the plain number, also with values hidden', async () => {
  routes()
  const user = await openTab()

  const petr = await screen.findByRole('article', { name: /PETR4/ })
  await user.click(within(petr).getByRole('button', { name: `Copiar 31/12/${THIS_YEAR} de PETR4` }))
  expect(await navigator.clipboard.readText()).toBe('6050,00')

  toggleHideValues()
  expect(await screen.findAllByText('R$ •••••')).not.toHaveLength(0)
  expect(petr).not.toHaveTextContent('R$ 6.050,00')
  await user.click(within(petr).getByRole('button', { name: `Copiar 31/12/${LAST_YEAR} de PETR4` }))
  expect(await navigator.clipboard.readText()).toBe('3025,00')
  await user.click(within(petr).getByRole('button', { name: 'Copiar discriminação de PETR4' }))
  expect(await navigator.clipboard.readText()).toBe('200 ações PETR4 — PETROLEO BRASILEIRO S.A. PETROBRAS. Custo médio R$ 30,25.')
  await user.click(within(petr).getByRole('button', { name: 'Copiar CNPJ de PETR4' }))
  expect(await navigator.clipboard.readText()).toBe('33.000.167/0001-01')
})

test('writes a sold-out position as sold in the year', async () => {
  routes(declaration({ assets: [asset({ ticker: 'HGLG11', tax_class: 'FII', group: '07', code: '03', quantity: '0E-8', avg_price: '0.00', cost: '0.00', name: null, cnpj: null })] }))
  await openTab()

  const fii = await screen.findByRole('article', { name: /HGLG11/ })
  expect(fii).toHaveTextContent('07-03')
  expect(fii).toHaveTextContent(`100 cotas HGLG11. Posição vendida em ${THIS_YEAR}.`)
})

test('asks the CNPJ where it is missing and shows the API error', async () => {
  const api = routes(
    declaration({ assets: [asset({ cnpj: null })] }),
    {
      'PUT /tax/cnpj/PETR4': async (request: Request) => {
        const { cnpj } = await request.json()
        return cnpj === '33.000.167/0001-01'
          ? { body: { ticker: 'PETR4', cnpj: '33000167000101' } }
          : { status: 422, body: { detail: { code: 'INVALID_CNPJ', message: 'bad' } } }
      },
      'PUT /fixed-income/7/cnpj': { body: {} },
    },
  )
  const user = await openTab()

  const petr = await screen.findByRole('article', { name: /PETR4/ })
  expect(petr).toHaveTextContent('CNPJ não encontrado')
  await user.click(within(petr).getByRole('button', { name: 'Informar CNPJ de PETR4' }))
  const dialog = screen.getByRole('dialog')
  const input = within(dialog).getByLabelText('CNPJ')
  expect(input).toHaveAttribute('maxLength', '18')
  await user.type(input, '11.111.111/1111-11')
  await user.click(within(dialog).getByRole('button', { name: 'Salvar' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('CNPJ inválido')

  await user.clear(input)
  await user.type(input, '33.000.167/0001-01')
  await user.click(within(dialog).getByRole('button', { name: 'Salvar' }))
  await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await api.sent('PUT /tax/cnpj/PETR4')).toEqual([{ cnpj: '11.111.111/1111-11' }, { cnpj: '33.000.167/0001-01' }])

  const cdb = screen.getByRole('article', { name: /CDB Banco X/ })
  await user.click(within(cdb).getByRole('button', { name: 'Informar CNPJ de CDB Banco X' }))
  await user.type(within(screen.getByRole('dialog')).getByLabelText('CNPJ'), '60701190000104')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Salvar' }))
  expect(await api.sent('PUT /fixed-income/7/cnpj')).toEqual([{ cnpj: '60701190000104' }])
})

test('shows the preview banner on the current year and always the codes banner', async () => {
  routes(declaration({ partial: true, end: `${THIS_YEAR}-12-05` }))
  await openTab()

  expect(await screen.findByText(`Prévia: valores até hoje (05/12/${THIS_YEAR}).`)).toBeInTheDocument()
  expect(screen.getByText('Códigos da declaração de 2026; confira quando a Receita publicar o programa de 2027.')).toBeInTheDocument()
  expect(screen.getByText(/informativos e não substituem/)).toBeInTheDocument()
})

test('no preview banner for a closed year', async () => {
  routes()
  await openTab()

  expect(await screen.findByText(/Códigos da declaração de 2026/)).toBeInTheDocument()
  expect(screen.queryByText(/Prévia/)).not.toBeInTheDocument()
})

test('Renda Variável splits Comum and FII and links months before the start to the opening dialog', async () => {
  const rows = [
    row(1, { calculated: false }),
    row(2, { calculated: false }),
    row(3, {
      comum_result: '2100.00',
      fii_result: '-300.00',
      comum_irrf: '0.10',
      fii_irrf: '0.05',
      comum_paid: '200.00',
      fii_paid: '114.85',
      comum_loss_before: '500.00',
      fii_loss_before: '80.00',
    }),
    ...Array.from({ length: 9 }, (_, i) => row(i + 4)),
  ]
  routes(declaration({ variable_income: rows, warnings: [{ code: 'BEFORE_START', months: rows.slice(0, 2).map((r) => r.month), tickers: [], fixed_income_ids: [], treasury_ids: [] }] }))
  const user = await openTab()

  const table = await screen.findByRole('table', { name: 'Renda Variável por mês' })
  const mar = within(table).getByRole('rowheader', { name: 'Mar' }).closest('tr')!
  for (const text of ['R$ 2.100,00', 'R$ -300,00', 'R$ 0,10', 'R$ 0,05', 'R$ 200,00', 'R$ 114,85']) expect(mar).toHaveTextContent(text)
  expect(screen.getByText(/Prejuízo até o mês anterior/)).toHaveTextContent('R$ 500,00')
  expect(screen.getByText(/Prejuízo até o mês anterior/)).toHaveTextContent('R$ 80,00')
  expect(screen.getByText(/divididos entre Comum e FII/)).toBeInTheDocument()
  expect(screen.getByText(/não foram calculados/)).toBeInTheDocument()

  const jan = within(table).getByRole('rowheader', { name: 'Jan' }).closest('tr')!
  await user.click(within(jan).getByRole('button', { name: 'antes do início do cálculo' }))
  expect(within(await screen.findByRole('dialog')).getByRole('heading', { name: 'Prejuízos iniciais' })).toBeInTheDocument()
})

test('says the months before the first sale were not calculated when the opening was never saved', async () => {
  routes(declaration({ warnings: [{ code: 'BEFORE_START', months: [`${THIS_YEAR}-01-01`], tickers: [], fixed_income_ids: [], treasury_ids: [] }] }), {
    'GET /tax/settings': { body: { start_month: null, comum_loss: '0.00', fii_loss: '0.00' } },
  })
  const user = await openTab()

  const note = await screen.findByText('Os meses antes da primeira venda não foram calculados.')
  await user.click(within(note.closest('li')!).getByRole('button', { name: 'Informar o início e os prejuízos' }))
  expect(await screen.findByRole('dialog')).toBeInTheDocument()
})

test('offers years back to the first purchase or investment, never a future one', async () => {
  routes(declaration(), {
    'GET /operations': { body: [{ id: 1, ticker: 'PETR4', op_type: 'BUY', date: `${THIS_YEAR - 3}-05-10`, quantity: '100', price: '30.00', fees: '0.00' }] },
    'GET /fixed-income': { body: [] },
  })
  await openTab()

  const select = screen.getByLabelText('Ano')
  await vi.waitFor(() => expect(within(select).getByRole('option', { name: String(THIS_YEAR - 3) })).toBeInTheDocument())
  expect(within(select).queryByRole('option', { name: String(THIS_YEAR + 1) })).not.toBeInTheDocument()
})

test('asks the bank CNPJ of investments redeemed within the year, which have no Bens item', async () => {
  const redeemed = { line: '06', cnpj: null, name: 'CDB Banco Y', tickers: [], fixed_income_ids: [9, 10], treasury_ids: [], cnpj_corrected: false, amount: '30.00' }
  const api = routes(
    declaration({
      fixed_income: [],
      exclusiva: [redeemed],
      warnings: [{ code: 'MISSING_CNPJ', tickers: [], fixed_income_ids: [9, 10], treasury_ids: [], months: [] }],
    }),
    {
      // Only the full list knows their names.
      'GET /fixed-income': { body: [{ id: 9, name: 'CDB Banco Y' }, { id: 10, name: 'CDB Banco Y 2' }] },
      'PUT /fixed-income/9/cnpj': { body: {} },
      'PUT /fixed-income/10/cnpj': { body: {} },
    },
  )
  const user = await openTab()

  expect(await screen.findByText(/Sem CNPJ: CDB Banco Y, CDB Banco Y 2\./)).toBeInTheDocument()
  const table = screen.getByRole('table', { name: /Tributação Exclusiva/ })
  await user.click(within(table).getByRole('button', { name: 'Informar CNPJ de CDB Banco Y' }))
  await user.type(within(screen.getByRole('dialog')).getByLabelText('CNPJ'), '60.701.190/0001-04')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Salvar' }))
  await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  // The line adds up both: the bank's CNPJ goes on each.
  expect(await api.sent('PUT /fixed-income/9/cnpj')).toEqual([{ cnpj: '60.701.190/0001-04' }])
  expect(await api.sent('PUT /fixed-income/10/cnpj')).toEqual([{ cnpj: '60.701.190/0001-04' }])
})

test('says the year has not started when the API refuses it', async () => {
  routes(declaration(), {
    [`GET /tax/${THIS_YEAR}/declaration`]: { status: 422, body: { detail: { code: 'YEAR_NOT_STARTED', message: 'not started' } } },
  })
  await openTab()
  expect(await screen.findByRole('alert')).toHaveTextContent(/ainda não começou/)
})

test('warns of bonus shares without a cost and links to the operations page', async () => {
  routes(declaration({ warnings: [{ code: 'BONUS_COST_MISSING', tickers: ['ITSA4', 'PETR4'], fixed_income_ids: [], treasury_ids: [], months: [] }] }))
  await openTab()

  const note = await screen.findByText(
    'Bonificação sem custo informado: ITSA4, PETR4. O custo dessas ações entra como zero na ficha de Bens e Direitos e a linha 18 fica de fora. Informe o custo na página de Operações.',
    { exact: false },
  )
  expect(within(note.closest('li')!).getByRole('link', { name: 'Abrir Operações' })).toHaveAttribute('href', '/operacoes')
})

test('reminds to add the broker to the discriminação', async () => {
  routes()
  await openTab()

  const bens = (await screen.findByRole('heading', { name: /Bens e Direitos/ })).closest('section')!
  expect(bens).toHaveTextContent('Acrescente na discriminação o nome da corretora onde os ativos estão custodiados.')
})

test('offers to delete a CNPJ only when it is the user correction', async () => {
  routes(
    declaration({
      assets: [asset(), asset({ ticker: 'VALE3', cnpj: '33592510000154', cnpj_corrected: true, name: 'VALE' })],
      isentos: [{ line: '09', cnpj: '60746948000112', name: 'ITAUSA', tickers: ['ITSA4'], fixed_income_ids: [], treasury_ids: [], cnpj_corrected: true, amount: '1.00' }],
    }),
  )
  const user = await openTab()

  // From B3: nothing to delete.
  await user.click(within(await screen.findByRole('article', { name: /PETR4/ })).getByRole('button', { name: 'Editar CNPJ de PETR4' }))
  expect(within(screen.getByRole('dialog')).queryByRole('button', { name: 'Apagar correção' })).not.toBeInTheDocument()
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }))

  await user.click(within(screen.getByRole('article', { name: /VALE3/ })).getByRole('button', { name: 'Editar CNPJ de VALE3' }))
  expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Apagar correção' })).toBeInTheDocument()
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }))

  const isentos = screen.getByRole('table', { name: /Rendimentos Isentos/ })
  await user.click(within(isentos).getByRole('button', { name: 'Editar CNPJ de ITSA4' }))
  expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Apagar correção' })).toBeInTheDocument()
})

test('never shows another year values, ready to copy, while a year loads', async () => {
  let answer: (reply: { body: Declaration }) => void = () => {}
  routes(declaration(), {
    'GET /operations': { body: [{ id: 1, ticker: 'PETR4', op_type: 'BUY', date: `${LAST_YEAR}-05-10`, quantity: '100', price: '30.00', fees: '0.00' }] },
    'GET /fixed-income': { body: [] },
    [`GET /tax/${LAST_YEAR}/declaration`]: () => new Promise((resolve) => (answer = resolve)),
  })
  const user = await openTab()
  await screen.findByRole('article', { name: /PETR4/ })

  const select = screen.getByLabelText('Ano')
  await vi.waitFor(() => expect(within(select).getByRole('option', { name: String(LAST_YEAR) })).toBeInTheDocument())
  await user.selectOptions(select, String(LAST_YEAR))

  expect(await screen.findByText('Carregando declaração…')).toBeInTheDocument()
  expect(screen.queryByRole('article', { name: /PETR4/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /^Copiar/ })).not.toBeInTheDocument()

  answer({ body: declaration({ year: LAST_YEAR, end: `${LAST_YEAR}-12-31` }) })
  expect(await screen.findByRole('article', { name: /PETR4/ })).toBeInTheDocument()
})
