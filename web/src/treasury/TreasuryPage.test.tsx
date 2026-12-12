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
