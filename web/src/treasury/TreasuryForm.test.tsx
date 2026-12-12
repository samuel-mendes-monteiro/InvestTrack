import { fireEvent, screen, within } from '@testing-library/react'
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

test('a Tesouro purchase uses the price of the chosen title, and the units fill the total', async () => {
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
  expect(within(dialog).queryByLabelText(/Preço unitário/)).not.toBeInTheDocument()
  expect(within(dialog).getByText(/R\$ 20\.476,77 por título/)).toBeInTheDocument()
  expect(within(dialog).getByText(/Selic \+ 0,05% a\.a\./)).toBeInTheDocument()
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '2')
  expect(within(dialog).getByLabelText(/^Valor total/)).toHaveValue('40.953,54')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  const [sent] = await api.sent('POST /treasury')
  expect(sent).toMatchObject({ kind: 'SELIC', maturity: '2029-03-01', quantity: '2', unit_price: '20476.77', wallet_id: null })
})

test('a total fills the units, in whole hundredths, and says what is really bought', async () => {
  const api = fakeApi({
    'GET /treasury/titles': { body: TITLES },
    'POST /treasury': { status: 201, body: {} },
  })
  const onClose = vi.fn()
  renderWithApp(<NewOperationDialog onClose={onClose} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro IPCA+ 2035' })

  await user.type(within(dialog).getByLabelText(/^Valor total/), '1000')
  expect(within(dialog).getByLabelText(/^Quantidade/)).toHaveValue('0,38')
  expect(within(dialog).getByText('0,38 título(s) = R$ 997,30.')).toBeInTheDocument()
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  const [sent] = await api.sent('POST /treasury')
  expect(sent).toMatchObject({ kind: 'IPCA', quantity: '0.38', unit_price: '2624.47' })
})

test('a purchase under R$ 30 is flagged and cannot be registered', async () => {
  fakeApi({ 'GET /treasury/titles': { body: TITLES } })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro IPCA+ 2035' })

  await user.type(within(dialog).getByLabelText(/^Quantidade/), '0,01') // R$ 26,24
  expect(within(dialog).getByText(/a partir de R\$ 30,00/)).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Registrar' })).toBeDisabled()

  await user.type(within(dialog).getByLabelText(/^Quantidade/), '{Backspace}2') // 0,02: R$ 52,49
  expect(within(dialog).queryByText(/a partir de R\$ 30,00/)).not.toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Registrar' })).toBeEnabled()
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
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '1')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('A quantidade vai em centésimos de título')
})


test('editing starts from the purchase, keeps its price and saves with PUT', async () => {
  const api = fakeApi({
    'GET /treasury/titles': { body: TITLES },
    'PUT /treasury/1': { body: treasury() },
  })
  const onClose = vi.fn()
  renderWithApp(<TreasuryForm purchase={treasury()} onClose={onClose} />)
  const user = userEvent.setup()

  expect(screen.getByLabelText('Data da compra')).toHaveValue('2025-06-02')
  expect(await screen.findByRole('option', { name: 'Tesouro Selic 2029' })).toBeInTheDocument()
  expect(screen.getByLabelText(/^Título/)).toHaveDisplayValue('Tesouro IPCA+ 2035')
  expect(screen.getByLabelText(/^Valor total/)).toHaveValue('3.450,00') // 1,5 at the R$ 2.300 paid
  const units = screen.getByLabelText(/^Quantidade/)
  expect(units).toHaveValue('1,5')
  await user.clear(units)
  await user.type(units, '2')
  expect(screen.getByLabelText(/^Valor total/)).toHaveValue('4.600,00')
  await user.click(screen.getByRole('button', { name: 'Salvar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(await api.sent('PUT /treasury/1')).toEqual([
    { kind: 'IPCA', maturity: '2035-05-15', start: '2025-06-02', quantity: '2', unit_price: '2300.00' },
  ])
})


test('a title not on sale on the chosen day is flagged and cannot be saved', async () => {
  const api = fakeApi({
    'GET /treasury/titles': (request) => {
      const day = new URL(request.url).searchParams.get('day')
      return { body: day === '2025-06-02' ? TITLES : [TITLES[1]] } // later: only the Selic
    },
  })
  renderWithApp(<TreasuryForm purchase={treasury()} onClose={() => {}} />)
  const user = userEvent.setup()
  await screen.findByRole('option', { name: 'Tesouro Selic 2029' })
  expect(screen.getByRole('button', { name: 'Salvar' })).toBeEnabled()

  fireEvent.change(screen.getByLabelText('Data da compra'), { target: { value: '2024-01-02' } })
  expect(await screen.findByText('O Tesouro IPCA+ 2035 não estava à venda em 02/01/2024. Escolha outra data ou outro título.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled()

  await user.selectOptions(screen.getByLabelText(/^Título/), 'Tesouro Selic 2029')
  expect(screen.queryByText(/não estava à venda/)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Salvar' })).toBeEnabled()
  expect(api.requests.some((r) => r.method === 'PUT')).toBe(false)
})

test('the price can be adjusted to the statement, and put back to the day', async () => {
  const api = fakeApi({
    'GET /treasury/titles': { body: TITLES },
    'POST /treasury': { status: 201, body: {} },
  })
  const onClose = vi.fn()
  renderWithApp(<NewOperationDialog onClose={onClose} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro IPCA+ 2035' })
  await user.type(within(dialog).getByLabelText(/^Quantidade/), '1')
  expect(within(dialog).queryByLabelText(/^Preço por título/)).not.toBeInTheDocument()

  await user.click(within(dialog).getByRole('button', { name: 'Ajustar preço' }))
  const price = within(dialog).getByLabelText(/^Preço por título/)
  expect(price).toHaveValue('2624,47')
  await user.clear(price)
  await user.type(price, '2630')
  expect(within(dialog).getByLabelText(/^Valor total/)).toHaveValue('2.630,00')

  await user.click(within(dialog).getByRole('button', { name: 'Usar o preço do dia' }))
  expect(within(dialog).queryByLabelText(/^Preço por título/)).not.toBeInTheDocument()
  expect(within(dialog).getByLabelText(/^Valor total/)).toHaveValue('2.624,47')

  await user.click(within(dialog).getByRole('button', { name: 'Ajustar preço' }))
  await user.clear(within(dialog).getByLabelText(/^Preço por título/))
  await user.type(within(dialog).getByLabelText(/^Preço por título/), '2630')
  await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))
  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  const [sent] = await api.sent('POST /treasury')
  expect(sent).toMatchObject({ kind: 'IPCA', quantity: '1', unit_price: '2630' })
})


test('a title whose hundredth costs over R$ 30 says its own minimum', async () => {
  fakeApi({ 'GET /treasury/titles': { body: TITLES } })
  renderWithApp(<NewOperationDialog onClose={() => {}} />)
  const { user, dialog } = await openTreasury()
  await within(dialog).findByRole('option', { name: 'Tesouro Selic 2029' })
  await user.selectOptions(within(dialog).getByLabelText(/^Título/), 'Tesouro Selic 2029')

  await user.type(within(dialog).getByLabelText(/^Valor total/), '100') // not even 0,01 título
  expect(within(dialog).getByLabelText(/^Quantidade/)).toHaveValue('0')
  expect(within(dialog).getByText('O mínimo do Tesouro Selic 2029 é 0,01 título: R$ 204,77.')).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Registrar' })).toBeDisabled()

  await user.type(within(dialog).getByLabelText(/^Valor total/), '0') // R$ 1.000: 0,04 título
  expect(within(dialog).queryByText(/O mínimo do/)).not.toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Registrar' })).toBeEnabled()
})
