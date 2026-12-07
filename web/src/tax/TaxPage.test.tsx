import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { taxDetail, taxMonth, taxYear } from '../test/samples'
import { todayIso } from '../format'
import { TaxPage } from './TaxPage'

const THIS_YEAR = new Date().getFullYear()
const JAN = taxMonth({
  month: '2026-01-01',
  stock_sales: '12400.00',
  comum_result: '800.00',
  comum_tax: '0.00',
  fii_result: '500.00',
  fii_tax: '80.00',
  darf: '16.00',
  due_date: '2026-02-27',
  status: 'PAID',
  paid_on: '2026-02-20',
  paid_amount: '16.00',
})
const FEB = taxMonth()
const MAR = taxMonth({
  month: '2026-03-01',
  stock_sales: '0.00',
  comum_result: '0.00',
  comum_tax: '0.00',
  darf: '0.00',
  irrf: '0.00',
  status: 'NO_TAX',
})

function routes(extra = {}) {
  return fakeApi({
    'GET /tax/settings': {
      body: { start_month: '2025-01-01', comum_loss: '0.00', fii_loss: '0.00' },
    },
    [`GET /tax/${THIS_YEAR}`]: {
      body: taxYear([FEB], {
        year: THIS_YEAR,
        comum_loss_end: '1200.00',
        fii_loss_end: '300.00',
        start_month: '2025-01-01',
      }),
    },
    'GET /tax/2025': { body: taxYear([]) },
    'GET /tax/2026': {
      body: taxYear([JAN, FEB, MAR], {
        comum_loss_end: '1200.00',
        fii_loss_end: '300.00',
        start_month: '2025-01-01',
      }),
    },
    ...extra,
  })
}

/** The years come with the first response, so wait for the option to exist. */
async function chooseYear(year: string) {
  const select = await screen.findByLabelText('Ano')
  await vi.waitFor(() => expect(within(select).getByRole('option', { name: year })).toBeInTheDocument())
  await userEvent.selectOptions(select, year)
}

async function openYear2026() {
  if (THIS_YEAR !== 2026) await chooseYear('2026')
}

test('shows the months of the year with DARF and due date', async () => {
  routes()
  renderWithApp(<TaxPage />)
  await openYear2026()

  const feb = (await screen.findByRole('button', { name: 'Fev' })).closest('tr')!
  expect(feb).toHaveTextContent('R$ 31.000,00')
  expect(feb).toHaveTextContent('R$ 314,85')
  expect(feb).toHaveTextContent('31/03')
  expect(within(feb).getByText('a pagar')).toBeInTheDocument()
  const jan = screen.getByRole('button', { name: 'Jan' }).closest('tr')!
  expect(jan).toHaveTextContent('isento') // 12.400 in stock sales, no tax
  expect(jan).toHaveTextContent('R$ 80,00')
  expect(
    within(jan).getByRole('button', {
      name: 'Desmarcar Janeiro de 2026 como pago',
    }),
  ).toBeInTheDocument()
  expect(screen.getByText(/Prejuízo a compensar/)).toHaveTextContent('Comum R$ 1.200,00 · FII R$ 300,00')
  expect(screen.getByText(/informativos e não substituem/)).toBeInTheDocument()
})

test('changes year', async () => {
  const api = routes()
  renderWithApp(<TaxPage />)
  await chooseYear('2025')
  await vi.waitFor(() => expect(api.requests.some((r) => new URL(r.url).pathname === '/api/tax/2025')).toBe(true))
})

test('marks a DARF as paid and unmarks it after confirming', async () => {
  const api = routes({
    'PUT /tax/darf/2026/2': { body: { ...FEB, status: 'PAID' } },
    'DELETE /tax/darf/2026/1': { status: 204 },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()
  const user = userEvent.setup()

  const feb = (await screen.findByRole('button', { name: 'Fev' })).closest('tr')!
  await user.click(
    within(feb).getByRole('button', {
      name: 'Marcar Fevereiro de 2026 como pago',
    }),
  )
  const sent = await api.sent('PUT /tax/darf/2026/2')
  expect(sent).toHaveLength(1)
  expect(sent[0].paid_on).toMatch(/^\d{4}-\d{2}-\d{2}$/)

  const jan = screen.getByRole('button', { name: 'Jan' }).closest('tr')!
  await user.click(
    within(jan).getByRole('button', {
      name: 'Desmarcar Janeiro de 2026 como pago',
    }),
  )
  await user.click(
    within(screen.getByRole('dialog')).getByRole('button', {
      name: 'Desmarcar',
    }),
  )
  await vi.waitFor(() => expect(api.requests.some((r) => r.method === 'DELETE')).toBe(true))
})

test('says prejuízo, not isento, in a month that closed at a loss', async () => {
  routes({
    'GET /tax/2026': {
      body: taxYear([
        taxMonth({ month: '2026-03-01', stock_sales: '9000.00', comum_result: '-1000.00', comum_tax: '0.00', darf: '0.00', status: 'NO_TAX' }),
      ]),
    },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()

  const mar = (await screen.findByRole('button', { name: 'Mar' })).closest('tr')!
  expect(mar).toHaveTextContent('prejuízo')
  expect(mar).not.toHaveTextContent('isento')
})

test('gives the missing-fees note once, naming every month it applies to', async () => {
  routes({
    'GET /tax/2026': {
      body: taxYear([
        taxMonth({ month: '2026-01-01', warnings: ['SALES_WITHOUT_FEES'] }),
        taxMonth({ month: '2026-02-01', warnings: ['SALES_WITHOUT_FEES'] }),
      ]),
    },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()

  const note = await screen.findByText(/vêm sem taxas/)
  expect(screen.getAllByText(/vêm sem taxas/)).toHaveLength(1)
  expect(note.closest('li')).toHaveTextContent(/^Jan, Fev:/)
})

test('shows the warnings of a month and the overdue hint', async () => {
  routes({
    'GET /tax/2026': {
      body: taxYear([
        taxMonth({
          status: 'OVERDUE',
          warnings: ['SAME_DAY_TRADES', 'SALES_WITHOUT_FEES', 'PAID_AMOUNT_DIFFERS', 'EXCLUDED_ASSETS'],
          paid_amount: '300.00',
        }),
      ]),
    },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()

  expect(await screen.findByText(/compra e venda do mesmo ativo no mesmo dia/)).toBeInTheDocument()
  expect(screen.getByText(/vêm sem taxas/)).toBeInTheDocument()
  expect(screen.getByText('Pago R$ 300,00, recalculado R$ 314,85.')).toBeInTheDocument()
  expect(screen.getByText(/ETFs de renda fixa ficam fora/)).toBeInTheDocument()
  expect(screen.getByText('vencido')).toBeInTheDocument()
  expect(screen.getByText(/Sicalc da Receita/)).toBeInTheDocument()
})

test('opens the month detail with each sale and its group', async () => {
  routes({ 'GET /tax/2026/2': { body: taxDetail() } })
  renderWithApp(<TaxPage />)
  await openYear2026()

  await userEvent.click(await screen.findByRole('button', { name: 'Fev' }))
  const dialog = await screen.findByRole('dialog')
  const sales = await within(dialog).findByRole('table', {
    name: 'Vendas do mês',
  })
  const row = within(sales).getByText('PETR4').closest('tr')!
  expect(row).toHaveTextContent('Comum')
  expect(row).toHaveTextContent('R$ 28.900,00')
  expect(row).toHaveTextContent('R$ 2.100,00')
  expect(dialog).toHaveTextContent('IRRF (estimado)')
  expect(dialog).toHaveTextContent('Código 6015')
})

test('edits the opening losses', async () => {
  const api = routes({
    'PUT /tax/settings': {
      body: {
        start_month: '2026-01-01',
        comum_loss: '1200.00',
        fii_loss: '0.00',
      },
    },
  })
  renderWithApp(<TaxPage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: 'Prejuízos iniciais' }))
  const dialog = screen.getByRole('dialog')
  const start = within(dialog).getByLabelText('Mês de início')
  await user.clear(start)
  await user.type(start, '2026-01')
  await user.type(within(dialog).getByLabelText('Prejuízo Comum (R$)'), '1.200,00')
  await user.click(within(dialog).getByRole('button', { name: 'Salvar' }))

  await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await api.sent('PUT /tax/settings')).toEqual([{ start_month: '2026-01-01', comum_loss: '1200.00', fii_loss: '0' }])
})

test('corrects an asset type from the detail', async () => {
  const api = routes({
    'GET /tax/2026/2': { body: taxDetail() },
    'PUT /tax/classes/PETR4': { body: { ticker: 'PETR4', tax_class: 'ETF' } },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()

  await userEvent.click(await screen.findByRole('button', { name: 'Fev' }))
  await userEvent.selectOptions(await screen.findByLabelText('Tipo de PETR4'), 'ETF')
  expect(await api.sent('PUT /tax/classes/PETR4')).toEqual([{ tax_class: 'ETF' }])
})

test('offers Unit as a type and explains the 11 tickers', async () => {
  const unit = { ...taxDetail().sales[0], ticker: 'TAEE11', tax_class: 'FII' as const, group: 'FII' as const }
  const api = routes({
    'GET /tax/2026/2': { body: taxDetail({ sales: [unit] }) },
    'PUT /tax/classes/TAEE11': { body: { ticker: 'TAEE11', tax_class: 'UNIT' } },
  })
  renderWithApp(<TaxPage />)
  await openYear2026()

  await userEvent.click(await screen.findByRole('button', { name: 'Fev' }))
  expect(await screen.findByText(/podem ser FII, ETF ou unit/)).toBeInTheDocument()
  await userEvent.selectOptions(screen.getByLabelText('Tipo de TAEE11'), 'Unit')
  expect(await api.sent('PUT /tax/classes/TAEE11')).toEqual([{ tax_class: 'UNIT' }])
})

test('shows an empty state without sales', async () => {
  routes({ 'GET /tax/2026': { body: taxYear([MAR]) } })
  renderWithApp(<TaxPage />)
  await openYear2026()
  expect(await screen.findByText(/Nenhuma venda em 2026/)).toBeInTheDocument()
})

test('reaches earlier years when the opening dialog was never saved', async () => {
  const api = routes({
    'GET /tax/settings': {
      body: { start_month: null, comum_loss: '0.00', fii_loss: '0.00' },
    },
    [`GET /tax/${THIS_YEAR}`]: {
      body: taxYear([], { year: THIS_YEAR, start_month: '2024-03-01' }),
    },
    'GET /tax/2024': {
      body: taxYear([taxMonth({ month: '2024-05-01', status: 'OVERDUE' })], {
        year: 2024,
        start_month: '2024-03-01',
      }),
    },
  })
  renderWithApp(<TaxPage />)
  const select = await screen.findByLabelText('Ano')
  await vi.waitFor(() => expect(within(select).getByRole('option', { name: '2024' })).toBeInTheDocument())
  await userEvent.selectOptions(select, '2024')
  expect(await screen.findByText('vencido')).toBeInTheDocument()
  expect(api.requests.some((r) => new URL(r.url).pathname === '/api/tax/2024')).toBe(true)
})

test('does not offer to mark the current month as paid', async () => {
  const month = todayIso().slice(0, 7)
  routes({
    [`GET /tax/${THIS_YEAR}`]: {
      body: taxYear([taxMonth({ month: `${month}-01`, status: 'DUE' })], {
        year: THIS_YEAR,
      }),
    },
  })
  renderWithApp(<TaxPage />)
  expect(await screen.findByText('mês em andamento')).toBeInTheDocument()
  expect(screen.queryByText('a pagar')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Marcar/ })).not.toBeInTheDocument()
})

test('keeps the title and the year select when the year fails to load', async () => {
  routes({
    [`GET /tax/${THIS_YEAR}`]: { status: 500, body: { detail: 'falhou' } },
  })
  renderWithApp(<TaxPage />)
  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Imposto de Renda' })).toBeInTheDocument()
  expect(screen.getByLabelText('Ano')).toBeInTheDocument()
})

test('shows the saved settings in the dialog even when they load late', async () => {
  routes({
    'GET /tax/settings': async () => {
      await new Promise((r) => setTimeout(r, 150))
      return {
        body: {
          start_month: '2025-01-01',
          comum_loss: '500.00',
          fii_loss: '0.00',
        },
      }
    },
  })
  renderWithApp(<TaxPage />)
  await userEvent.click(await screen.findByRole('button', { name: 'Prejuízos iniciais' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByLabelText('Mês de início')).toHaveValue('2025-01')
  expect(within(dialog).getByLabelText('Prejuízo Comum (R$)')).toHaveValue('500,00')
})

test('tells that tax covers every wallet', async () => {
  routes({ 'GET /wallets': { body: [] } })
  const { unmount } = renderWithApp(<TaxPage />, { wallet: 3 })
  expect(await screen.findByText('O imposto considera todas as carteiras.')).toBeInTheDocument()
  unmount()
  routes()
  renderWithApp(<TaxPage />)
  await screen.findByText('Imposto de Renda')
  expect(screen.queryByText('O imposto considera todas as carteiras.')).not.toBeInTheDocument()
})

test('asks for operations and fixed income of every wallet, whichever is selected', async () => {
  const api = routes({
    'GET /wallets': { body: [] },
    'GET /operations': { body: [] },
    'GET /fixed-income': { body: [] },
    [`GET /tax/${THIS_YEAR}/declaration`]: { status: 422, body: { detail: { code: 'YEAR_NOT_STARTED', message: 'x' } } },
  })
  renderWithApp(<TaxPage />, { wallet: 3 })
  // The annual tab looks the investments up too.
  await userEvent.click(await screen.findByRole('tab', { name: 'Declaração anual' }))
  const calls = (path: string) => api.requests.filter((r) => new URL(r.url).pathname === path)
  await vi.waitFor(() => expect(calls(`/api/tax/${THIS_YEAR}/declaration`).length).toBeGreaterThan(0))
  await vi.waitFor(() => {
    expect(calls('/api/operations').length).toBeGreaterThan(0)
    expect(calls('/api/fixed-income').length).toBeGreaterThan(1) // the page's and the tab's
  })
  for (const r of [...calls('/api/operations'), ...calls('/api/fixed-income')]) {
    expect(new URL(r.url).searchParams.has('wallet')).toBe(false)
  }
})

test('shows the disclaimer once, over both tabs', async () => {
  routes({
    [`GET /tax/${THIS_YEAR}/declaration`]: { status: 422, body: { detail: { code: 'YEAR_NOT_STARTED', message: 'x' } } },
  })
  renderWithApp(<TaxPage />)
  expect(await screen.findAllByText(/Confira os dados antes de pagar um DARF/)).toHaveLength(1)
  await userEvent.click(await screen.findByRole('tab', { name: 'Declaração anual' }))
  expect(screen.getAllByText(/Confira os dados antes de pagar um DARF/)).toHaveLength(1)
})
