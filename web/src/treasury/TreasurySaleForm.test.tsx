import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { NewOperationDialog } from '../operations/NewOperationDialog'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { treasury, treasuryHistory } from '../test/samples'

const SELIC = treasury({ id: 2, kind: 'SELIC', maturity: '2029-03-01', label: 'Tesouro Selic 2029', held: '3', start: '2026-01-05' })
const SOLD = treasury({ id: 3, status: 'SOLD', held: '0' })

async function openSale() {
  const user = userEvent.setup()
  const dialog = screen.getByRole('dialog', { name: 'Nova operação' })
  await user.click(within(dialog).getByRole('button', { name: 'Tesouro Direto' }))
  await user.click(within(dialog).getByRole('button', { name: 'Venda (resgate)' }))
  return { user, dialog }
}

test('a sale pre-fills the buy-back price of the day and posts to the purchase', async () => {
  const api = fakeApi({
    'GET /treasury': { body: [treasury(), SELIC, SOLD] },
    'GET /treasury/history': {
      body: treasuryHistory({
        points: [
          { date: '2026-03-02', pu_sell: '2500.00', rate_sell: '7.4' },
          { date: '2026-03-03', pu_sell: '2510.55', rate_sell: '7.3' },
          { date: '2026-03-04', pu_sell: '2520.00', rate_sell: '7.2' },
        ],
      }),
    },
    'POST /treasury/1/sales': { status: 201, body: treasury() },
  })
  const onClose = vi.fn()
  renderWithApp(<NewOperationDialog onClose={onClose} />)
  const { user, dialog } = await openSale()

  const purchase = await within(dialog).findByLabelText('Compra')
  // Only what is still held can be sold.
  expect(within(purchase).getAllByRole('option').map((o) => o.textContent)).toEqual([
    'Tesouro IPCA+ 2035 · comprado em 02/06/2025 · 1,5 título(s)',
    'Tesouro Selic 2029 · comprado em 05/01/2026 · 3 título(s)',
  ])
  fireEvent.change(within(dialog).getByLabelText('Data da venda'), { target: { value: '2026-03-03' } })
  expect(await within(dialog).findByText(/R\$ 2\.510,55 por título · recompra do Tesouro em 03\/03\/2026/)).toBeInTheDocument()
  expect(within(dialog).queryByLabelText(/Preço unitário/)).not.toBeInTheDocument()
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '2')
  expect(within(dialog).getByLabelText(/^Valor total/)).toHaveValue('5.021,10')
  await user.click(within(dialog).getByRole('button', { name: 'Vender' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(await api.sent('POST /treasury/1/sales')).toEqual([{ date: '2026-03-03', quantity: '2', unit_price: '2510.55' }])
})

test('selling more than held shows why', async () => {
  fakeApi({
    'GET /treasury': { body: [treasury()] },
    'GET /treasury/history': { body: treasuryHistory() },
    'POST /treasury/1/sales': {
      status: 422,
      body: { detail: { code: 'SALE_TOO_LARGE', message: 'x', date: '2026-03-03', available: '1.5' } },
    },
  })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { user, dialog } = await openSale()
  await within(dialog).findByLabelText('Compra')
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '9')
  await user.click(within(dialog).getByRole('button', { name: 'Vender' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('havia só 1,5 título(s)')
})

test('without anything held there is nothing to sell', async () => {
  fakeApi({ 'GET /treasury': { body: [SOLD] } })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { dialog } = await openSale()
  expect(await within(dialog).findByText(/Nenhum título do Tesouro para vender/)).toBeInTheDocument()
})


test('a total to redeem fills the units, and the price can be adjusted', async () => {
  const api = fakeApi({
    'GET /treasury': { body: [treasury()] },
    'GET /treasury/history': { body: treasuryHistory() }, // last price 2.598,40
    'POST /treasury/1/sales': { status: 201, body: treasury() },
  })
  const onClose = vi.fn()
  renderWithApp(<NewOperationDialog onClose={onClose} />)
  const { user, dialog } = await openSale()
  await within(dialog).findByText(/R\$ 2\.598,40 por título/)

  await user.type(within(dialog).getByLabelText(/^Valor total/), '1000')
  expect(within(dialog).getByLabelText(/^Quantidade/)).toHaveValue('0,38')
  expect(within(dialog).getByText('0,38 título(s) = R$ 987,39.')).toBeInTheDocument()

  await user.click(within(dialog).getByRole('button', { name: 'Ajustar preço' }))
  const price = within(dialog).getByLabelText(/^Preço por título/)
  expect(price).toHaveValue('2598,4')
  await user.clear(price)
  await user.type(price, '2500')
  expect(within(dialog).getByLabelText(/^Quantidade/)).toHaveValue('0,4')
  await user.click(within(dialog).getByRole('button', { name: 'Vender' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(await api.sent('POST /treasury/1/sales')).toEqual([{ date: expect.any(String), quantity: '0.4', unit_price: '2500' }])
})
