import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { NewOperationDialog } from '../operations/NewOperationDialog'
import { treasury } from '../test/samples'
import { TreasuryForm } from './TreasuryForm'

const TITLES = [
  { kind: 'IPCA', maturity: '2035-05-15', label: 'Tesouro IPCA+ 2035', pu_buy: '2624.47', rate_buy: '7.46' },
  { kind: 'SELIC', maturity: '2029-03-01', label: 'Tesouro Selic 2029', pu_buy: '20476.77', rate_buy: '0.05' },
]

async function openTreasury() {
  const user = userEvent.setup()
  const dialog = screen.getByRole('dialog', { name: 'Nova operação' })
  await user.click(within(dialog).getByRole('button', { name: 'Tesouro Direto' }))
  return { user, dialog }
}

test('a Tesouro purchase pre-fills the price of the chosen title', async () => {
  const api = fakeApi({
    'GET /treasury/titles': { body: TITLES },
    'POST /treasury': { status: 201, body: {} },
  })
  const onClose = vi.fn()
  renderWithApp(<NewOperationDialog onClose={onClose} />)
  const { user, dialog } = await openTreasury()

  const title = within(dialog).getByLabelText(/^Título/)
  await within(dialog).findByRole('option', { name: 'Tesouro Selic 2029' })
  await user.selectOptions(title, 'Tesouro Selic 2029')
  expect(within(dialog).getByLabelText('Preço unitário (R$)')).toHaveValue('20476,77')
  expect(within(dialog).getByText(/Selic \+ 0,05% a\.a\./)).toBeInTheDocument()
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '0,5')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  const [sent] = await api.sent('POST /treasury')
  expect(sent).toMatchObject({ kind: 'SELIC', maturity: '2029-03-01', quantity: '0.5', unit_price: '20476.77', wallet_id: null })
})

test('the titles follow the purchase date', async () => {
  const api = fakeApi({ 'GET /treasury/titles': { body: TITLES } })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro IPCA+ 2035' })

  const date = within(dialog).getByLabelText('Data da compra')
  await user.clear(date)
  await user.type(date, '2026-03-02')
  await vi.waitFor(() =>
    expect(api.requests.some((r) => new URL(r.url).searchParams.get('day') === '2026-03-02')).toBe(true),
  )
})

test('without prices yet the form says so', async () => {
  fakeApi({ 'GET /treasury/titles': { body: [] } })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { dialog } = await openTreasury()
  expect(await within(dialog).findByText(/preços do Tesouro/)).toBeInTheDocument()
})

test('an invalid purchase shows the API message', async () => {
  fakeApi({
    'GET /treasury/titles': { body: TITLES },
    'POST /treasury': { status: 422, body: { detail: { code: 'INVALID_TREASURY', message: 'quantity must be in hundredths of a title' } } },
  })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro IPCA+ 2035' })
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '0,005')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('A quantidade vai em centésimos de título')
})


test('editing starts from the purchase, keeps its price and saves with PUT', async () => {
  const api = fakeApi({
    'GET /treasury/titles': { body: [] }, // no longer on sale that day: the purchase's title still shows
    'PUT /treasury/1': { body: treasury() },
  })
  const onClose = vi.fn()
  renderWithApp(<TreasuryForm purchase={treasury()} onClose={onClose} />)
  const user = userEvent.setup()

  expect(screen.getByLabelText('Data da compra')).toHaveValue('2025-06-02')
  expect(screen.getByLabelText(/^Título/)).toHaveDisplayValue('Tesouro IPCA+ 2035')
  expect(screen.getByLabelText('Preço unitário (R$)')).toHaveValue('2300')
  const units = screen.getByLabelText(/^Quantidade/)
  expect(units).toHaveValue('1,5')
  await user.clear(units)
  await user.type(units, '2')
  await user.click(screen.getByRole('button', { name: 'Salvar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(await api.sent('PUT /treasury/1')).toEqual([
    { kind: 'IPCA', maturity: '2035-05-15', start: '2025-06-02', quantity: '2', unit_price: '2300' },
  ])
})
