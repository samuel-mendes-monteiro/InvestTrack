import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { income, month, operation, wallet } from '../test/samples'
import { IncomePage } from './IncomePage'

const INCOMES = [
  income({ date: '2026-03-20', net: '45.12' }),
  income({ id: 7, source: 'MANUAL', ticker: 'AAPL34', date: '2026-05-10', amount: '10.00', tax: '3.00', net: '7.00', record_date: null, quantity: null, rate: null }),
  income({ income_type: 'JCP', date: '2025-12-15', amount: '100.00', tax: '15.00', net: '85.00' }),
  income({ date: '2026-12-01', net: '30.00', pending: true }),
  income({ ticker: 'HGLG11', income_type: 'DISTRIBUTION', date: '2026-12-14', net: '11.00', pending: true }),
]

function metric(label: string) {
  return screen.getByText(label, { selector: '.metric-label' }).parentElement!
}

function routes(extra = {}) {
  return fakeApi({
    'GET /income': { body: INCOMES },
    'GET /operations': { body: [operation(), operation({ id: 2, ticker: 'AAPL34' })] },
    'GET /income/monthly': (request) => {
      const year = new URL(request.url).searchParams.get('year')
      return { body: year === '2026' ? [month(2026, 3, { dividend: '45.12' }), month(2026, 5, { dividend: '7.00' })] : [month(2025, 12, { jcp: '85.00' })] }
    },
    ...extra,
  })
}

test('splits pending and received, newest year first, with exact totals', async () => {
  routes()
  renderWithApp(<IncomePage />)

  const pending = await screen.findByRole('region', { name: 'A receber' })
  expect(pending).toHaveTextContent('R$ 41,00')
  expect(pending).toHaveTextContent('2 pagamentos')
  expect(within(screen.getByRole('table', { name: 'A receber' })).getAllByRole('row')).toHaveLength(3)

  expect(screen.getByRole('heading', { name: 'Recebidos em 2026' })).toBeInTheDocument()
  // The year's net total is the page's big number.
  expect(metric('Recebido em 2026')).toHaveTextContent('R$ 52,12')
  expect(metric('IR retido no ano')).toHaveTextContent('R$ 3,00')
  expect(metric('A receber')).toHaveTextContent('R$ 41,00')
  expect(await screen.findByText('R$ 26,06')).toBeInTheDocument() // 52.12 / 2 months
})

test("received income is grouped by month, newest first, with each month's total", async () => {
  routes()
  renderWithApp(<IncomePage />)

  const received = await screen.findByRole('table', { name: 'Recebidos' })
  const months = within(received).getAllByRole('columnheader').filter((h) => h.getAttribute('scope') === 'colgroup')
  expect(months.map((m) => m.textContent)).toEqual(['Maio de 2026', 'Março de 2026'])
  // Each month's net total sits on its heading's row, under Líquido.
  expect(months[0].closest('tr')).toHaveTextContent('R$ 7,00')
  expect(months[1].closest('tr')).toHaveTextContent('R$ 45,12')
  const rows = within(received).getAllByRole('row').map((r) => r.textContent ?? '')
  expect(rows.findIndex((r) => r.includes('10/05/2026'))).toBeLessThan(rows.findIndex((r) => r.includes('20/03/2026')))
  // The manual one says so beside its ticker.
  expect(within(received).getByText('Manual')).toBeInTheDocument()
})

test('choosing another year asks the API for its months', async () => {
  const api = routes()
  renderWithApp(<IncomePage />)
  await userEvent.selectOptions(await screen.findByLabelText('Ano'), '2025')

  expect(metric('Recebido em 2025')).toHaveTextContent('R$ 85,00')
  expect(screen.getByRole('heading', { name: 'Recebidos em 2025' })).toBeInTheDocument()
  await vi.waitFor(() =>
    expect(api.requests.map((r) => new URL(r.url).search)).toContain('?year=2025'),
  )
})

test('only manual income can be deleted', async () => {
  const api = routes({ 'DELETE /income/7': { status: 204 } })
  renderWithApp(<IncomePage />)

  const received = await screen.findByRole('table', { name: 'Recebidos' })
  expect(within(received).getAllByRole('button')).toHaveLength(1)
  await userEvent.click(within(received).getByRole('button', { name: 'Apagar provento #7' }))

  const dialog = screen.getByRole('dialog', { name: 'Apagar provento?' })
  expect(dialog).toHaveTextContent('Dividendo de AAPL34 em 10/05/2026, R$ 7,00 líquido')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apagar' }))
  await vi.waitFor(() => expect(api.requests.some((r) => r.method === 'DELETE')).toBe(true))
})

test('registers manual income for a ticker from the portfolio', async () => {
  const api = routes({ 'POST /income': { status: 201, body: INCOMES[1] } })
  renderWithApp(<IncomePage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: 'Registrar provento manual' }))
  const dialog = screen.getByRole('dialog', { name: 'Registrar provento' })
  await user.click(within(dialog).getByLabelText('JCP'))
  await user.selectOptions(within(dialog).getByLabelText('Ticker'), 'AAPL34')
  await user.clear(within(dialog).getByLabelText('Data de pagamento'))
  await user.type(within(dialog).getByLabelText('Data de pagamento'), '2026-05-10')
  await user.type(within(dialog).getByLabelText('Valor bruto (R$)'), '1.234,56')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar provento' }))

  await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await api.sent('POST /income')).toEqual([
    { ticker: 'AAPL34', income_type: 'JCP', date: '2026-05-10', amount: '1234.56', tax: '0', wallet_id: null },
  ])
})

test('with nothing received yet it says so', async () => {
  fakeApi({ 'GET /income': { body: [] }, 'GET /operations': { body: [] } })
  renderWithApp(<IncomePage />)
  expect(await screen.findByText('Nenhum provento recebido ainda.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Registrar provento manual' })).toBeDisabled()
})

test('moves a manual income to another wallet', async () => {
  const api = routes({
    'GET /wallets': { body: [wallet()] },
    'PUT /income/7/wallet': { body: INCOMES[1] },
  })
  renderWithApp(<IncomePage />)

  const received = await screen.findByRole('table', { name: 'Recebidos' })
  await userEvent.selectOptions(await within(received).findByLabelText('Mover provento #7 para…'), 'Aposentadoria')
  await vi.waitFor(() => expect(api.requests.some((r) => r.url.endsWith('/income/7/wallet'))).toBe(true))
  expect(await api.sent('PUT /income/7/wallet')).toEqual([{ wallet_id: 3 }])
})
