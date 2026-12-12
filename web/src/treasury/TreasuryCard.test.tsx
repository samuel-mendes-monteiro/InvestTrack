import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { treasury } from '../test/samples'
import { TreasuryCard } from './TreasuryCard'

const SELIC = treasury({
  id: 2,
  kind: 'SELIC',
  maturity: '2029-03-01',
  label: 'Tesouro Selic 2029',
  rate: '0.05',
  principal: '1000.00',
  gross: '1100.05',
  custody: '0.00',
  net: '1080.10',
  gross_return: '10.01',
})

function total(label: string) {
  return screen.getByText(label, { selector: 'dt' }).parentElement!
}

test('lists each purchase with its values and the exact totals', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury(), SELIC] } })
  renderWithApp(<TreasuryCard />)

  const table = await screen.findByRole('table', { name: 'Títulos do Tesouro' })
  const row = within(table).getByRole('row', { name: /Tesouro IPCA\+ 2035/ })
  expect(row).toHaveTextContent('IPCA + 7,16% a.a.')
  expect(row).toHaveTextContent('R$ 3.810,29')
  expect(within(table).getByRole('row', { name: /Tesouro Selic 2029/ })).toHaveTextContent('Selic + 0,05% a.a.')
  expect(total('Aplicado')).toHaveTextContent('R$ 4.450,00')
  expect(total('Valor bruto')).toHaveTextContent('R$ 4.997,65')
  expect(total('Valor líquido')).toHaveTextContent('R$ 4.890,39')
  expect(screen.getByRole('link', { name: /variações/ })).toHaveAttribute('href', '/tesouro')
})

test('totals are unknown while the prices download', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury({ as_of: null, gross: null, net: null, custody: null })] } })
  renderWithApp(<TreasuryCard />)
  expect(await screen.findByText(/Aguardando os preços do Tesouro/)).toBeInTheDocument()
  expect(total('Valor líquido')).toHaveTextContent('—')
})

test('nothing to show without purchases', async () => {
  const api = fakeApi({ 'GET /treasury': { body: [] } })
  const { container } = renderWithApp(<TreasuryCard />)
  await vi_wait(() => api.requests.length > 0)
  expect(container).toBeEmptyDOMElement()
})

test('a purchase can be deleted after confirming', async () => {
  const api = fakeApi({ 'GET /treasury': { body: [treasury()] }, 'DELETE /treasury/1': { status: 204 } })
  renderWithApp(<TreasuryCard />)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Apagar Tesouro IPCA+ 2035' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Apagar' }))
  await expect.poll(() => api.requests.some((r) => r.method === 'DELETE')).toBe(true)
})

async function vi_wait(done: () => boolean) {
  await expect.poll(done).toBe(true)
}

test('fits in fewer columns: date and rate under the title, custody under the net value', async () => {
  fakeApi({ 'GET /treasury': { body: [treasury({ custody: '12.92' }), SELIC] } })
  renderWithApp(<TreasuryCard />)

  const table = await screen.findByRole('table', { name: 'Títulos do Tesouro' })
  expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
    'Título',
    'Qtd.',
    'Aplicado',
    'Bruto',
    'Líquido',
    'Rent. bruta',
    'Ações',
  ])
  const row = within(table).getByRole('row', { name: /Tesouro IPCA\+ 2035/ })
  expect(row).toHaveTextContent('02/06/2025 · IPCA + 7,16% a.a.')
  expect(row).toHaveTextContent('custódia R$ 12,92')
  // No custody (Selic under R$ 10 mil): nothing under the net value.
  expect(within(table).getByRole('row', { name: /Tesouro Selic 2029/ })).not.toHaveTextContent('custódia')
})
