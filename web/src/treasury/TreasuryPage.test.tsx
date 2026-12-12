import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { treasury, treasuryHistory } from '../test/samples'
import { TreasuryPage } from './TreasuryPage'

test('shows each purchase against today and how the price moved', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury()] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)

  const table = await screen.findByRole('table', { name: 'Suas compras' })
  const row = within(table).getByRole('row', { name: /Tesouro IPCA\+ 2035/ })
  expect(row).toHaveTextContent('02/06/2025')
  expect(row).toHaveTextContent('R$ 2.300,00') // paid per unit
  expect(row).toHaveTextContent('R$ 2.598,40') // today's buy-back price
  expect(row).toHaveTextContent('12,97%')

  const changes = await screen.findByRole('list', { name: 'Variação do preço' })
  expect(changes).toHaveTextContent('No dia+0,32%')
  expect(changes).toHaveTextContent('30 dias-1,20%')
  expect(changes).toHaveTextContent('12 meses+9,85%')
})

test('the period picks how far back the chart goes', async () => {
  const api = fakeApi({ 'GET /treasury': { body: [treasury()] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)
  const user = userEvent.setup()
  await screen.findByRole('list', { name: 'Variação do preço' })
  await user.click(screen.getByRole('button', { name: '1A' }))
  await expect
    .poll(() => api.requests.map((r) => new URL(r.url).searchParams.get('since')).filter(Boolean))
    .toContain(oneYearAgo())
  const asked = new URL(api.requests.find((r) => r.url.includes('/history'))!.url).searchParams
  expect(asked.get('kind')).toBe('IPCA')
  expect(asked.get('maturity')).toBe('2035-05-15')
})

test('without purchases, says how to add one', async () => {
  fakeApi({ 'GET /treasury': { body: [] } })
  renderWithApp(<TreasuryPage />)
  expect(await screen.findByText(/Nova operação/)).toBeInTheDocument()
})

test('Educa+ paying its monthly installments is flagged', async () => {
  const educa = treasury({ kind: 'EDUCA', maturity: '2030-12-15', label: 'Tesouro Educa+ 2026', start: '2023-03-01' })
  fakeApi({ 'GET /treasury': { body: [educa] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)
  expect(await screen.findByText(/parcelas mensais/)).toBeInTheDocument()
})

function oneYearAgo(): string {
  const d = new Date()
  d.setFullYear(d.getFullYear() - 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}


test('lists the semiannual interest received, with its tax, and flags an estimate', async () => {
  const js = treasury({
    kind: 'IPCA_JS',
    label: 'Tesouro IPCA+ com Juros Semestrais 2035',
    coupons: [
      { date: '2025-11-17', quantity: '1.5', gross: '44.10', ir: '9.92', net: '34.18', estimated: false },
      { date: '2026-05-15', quantity: '1.5', gross: '45.00', ir: '7.88', net: '37.12', estimated: true },
    ],
  })
  fakeApi({ 'GET /treasury': { body: [js] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)

  const table = await screen.findByRole('table', { name: 'Juros recebidos' })
  const rows = within(table).getAllByRole('row').slice(1) // newest first, after the header
  expect(rows[0]).toHaveTextContent('15/05/2026')
  expect(rows[0]).toHaveTextContent('Juros Semestrais 2035')
  expect(rows[0]).toHaveTextContent('R$ 45,00')
  expect(rows[0]).toHaveTextContent('R$ 7,88')
  expect(rows[0]).toHaveTextContent('R$ 37,12')
  expect(rows[0]).toHaveTextContent('estimativa')
  expect(rows[1]).toHaveTextContent('17/11/2025')
  expect(rows[1]).not.toHaveTextContent('estimativa')
  expect(screen.getByText(/R\$ 71,30 líquidos/)).toBeInTheDocument()
})

test('without semiannual interest there is no interest table', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury()] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)
  await screen.findByRole('table', { name: 'Suas compras' })
  expect(screen.queryByRole('table', { name: 'Juros recebidos' })).not.toBeInTheDocument()
})

test('the purchases fit in fewer columns: date and rate under the title', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury()] }, 'GET /treasury/history': { body: treasuryHistory() } })
  renderWithApp(<TreasuryPage />)

  const table = await screen.findByRole('table', { name: 'Suas compras' })
  expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
    'Título',
    'Qtd.',
    'Preço pago',
    'Preço hoje',
    'Variação',
    'Líquido',
    'Ações',
  ])
  expect(within(table).getByRole('row', { name: /Tesouro IPCA\+ 2035/ })).toHaveTextContent(
    '02/06/2025 · IPCA + 7,16% a.a.',
  )
})

test('a purchase can be edited and deleted from the page, as on the Carteira', async () => {
  const api = fakeApi({
    'GET /treasury': { body: [treasury()] },
    'GET /treasury/history': { body: treasuryHistory() },
    'GET /treasury/titles': { body: [] },
    'DELETE /treasury/1': { status: 204 },
  })
  renderWithApp(<TreasuryPage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: 'Editar Tesouro IPCA+ 2035' }))
  const dialog = screen.getByRole('dialog', { name: 'Editar Tesouro IPCA+ 2035' })
  expect(within(dialog).getByLabelText('Data da compra')).toHaveValue('2025-06-02')
  await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }))

  await user.click(screen.getByRole('button', { name: 'Apagar Tesouro IPCA+ 2035' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Apagar' }))
  await expect.poll(() => api.requests.some((r) => r.method === 'DELETE')).toBe(true)
})
