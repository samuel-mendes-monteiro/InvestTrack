import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { fixedIncome, operation, treasury, wallet } from '../test/samples'
import { OperationForm } from './OperationForm'
import { OperationsPage } from './OperationsPage'

const OPERATIONS = [
  operation(),
  operation({ id: 2, ticker: 'VALE3', op_type: 'SELL', date: '2026-04-01', quantity: '10', price: '60.5', fees: '0' }),
]

test('lists operations and filters by ticker', async () => {
  fakeApi({ 'GET /operations': { body: OPERATIONS }, 'GET /stock-events': { body: [] } })
  renderWithApp(<OperationsPage />)

  expect(await screen.findByRole('row', { name: /VALE3/ })).toHaveTextContent('01/04/2026VendaVALE310R$ 60,50R$ 0,00')
  await userEvent.selectOptions(screen.getByLabelText('Ativo'), 'PETR4')
  expect(screen.queryByRole('row', { name: /VALE3/ })).not.toBeInTheDocument()
  expect(screen.getByRole('row', { name: /PETR4/ })).toBeInTheDocument()
})

test('totals what the table shows, exactly, newest operation first', async () => {
  fakeApi({ 'GET /operations': { body: OPERATIONS }, 'GET /stock-events': { body: [] } })
  renderWithApp(<OperationsPage />)
  const metric = (label: string) => screen.getByText(label, { selector: '.metric-label' }).parentElement!

  const table = await screen.findByRole('table', { name: 'Operações' })
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual(['VALE3', 'PETR4'])
  // A buy costs price x quantity plus fees; a sale brings in price x quantity minus fees.
  expect(rows[1]).toHaveTextContent('R$ 3.004,90')
  expect(metric('Total comprado')).toHaveTextContent('R$ 3.004,90')
  expect(metric('Total vendido')).toHaveTextContent('R$ 605,00')
  expect(metric('Taxas pagas')).toHaveTextContent('R$ 4,90')

  await userEvent.selectOptions(screen.getByLabelText('Ativo'), 'VALE3')
  expect(metric('Operações')).toHaveTextContent('1VALE3')
  expect(metric('Total comprado')).toHaveTextContent('R$ 0,00')
})

test('fixed income joins the history: application, redemptions and the end', async () => {
  const cdb = fixedIncome({
    start: '2026-01-05',
    partial_redemptions: [{ id: 9, date: '2026-06-01', gross: '1000.00', iof: '0', ir: '20', net: '980' }],
    redeemed_on: '2026-11-10',
    status: 'REDEEMED',
    gross: '4500.00',
  })
  fakeApi({ 'GET /operations': { body: OPERATIONS }, 'GET /fixed-income': { body: [cdb] }, 'GET /stock-events': { body: [] } })
  renderWithApp(<OperationsPage />)
  const metric = (label: string) => screen.getByText(label, { selector: '.metric-label' }).parentElement!

  expect(await screen.findByRole('row', { name: /Aplicação/ })).toHaveTextContent('05/01/2026AplicaçãoCDB Banco X CDB———R$ 5.000,00')
  expect(screen.getByRole('row', { name: /Resgate total/ })).toHaveTextContent('10/11/2026')
  expect(screen.getByRole('row', { name: /01\/06\/2026/ })).toHaveTextContent('R$ 1.000,00')

  await userEvent.selectOptions(screen.getByLabelText('Ativo'), 'CDB Banco X')
  expect(metric('Operações')).toHaveTextContent('3CDB Banco X')
  expect(metric('Total comprado')).toHaveTextContent('R$ 5.000,00')
  expect(metric('Total vendido')).toHaveTextContent('R$ 5.500,00')

  await userEvent.click(screen.getByRole('button', { name: 'Editar CDB Banco X' }))
  expect(screen.getByRole('dialog', { name: 'Editar CDB Banco X' })).toBeInTheDocument()
})

test('creating an operation sends exact decimals typed the Brazilian way', async () => {
  const api = fakeApi({ 'POST /operations': { status: 201, body: operation() } })
  const onClose = vi.fn()
  renderWithApp(<OperationForm onClose={onClose} />)
  const user = userEvent.setup()

  await user.type(screen.getByLabelText('Ticker'), 'petr4 ')
  await user.selectOptions(screen.getByLabelText(/Classe do ativo/), 'FII')
  await user.clear(screen.getByLabelText('Data'))
  await user.type(screen.getByLabelText('Data'), '2026-03-10')
  await user.type(screen.getByLabelText('Quantidade'), '1.000')
  await user.type(screen.getByLabelText('Preço unitário (R$)'), '30,5')
  await user.click(screen.getByRole('button', { name: 'Registrar' }))

  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(await api.sent('POST /operations')).toEqual([
    {
      op_type: 'BUY',
      ticker: 'PETR4',
      asset_type: 'FII',
      date: '2026-03-10',
      quantity: '1.000', // no comma: a dot is the decimal point, as the API reads it
      price: '30.5',
      fees: '0',
      wallet_id: null,
    },
  ])
})

test('a missing field is caught before the API', async () => {
  const api = fakeApi({})
  renderWithApp(<OperationForm onClose={() => {}} />)
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Ticker'), 'PETR4')
  await user.type(screen.getByLabelText('Quantidade'), '100')
  await user.click(screen.getByRole('button', { name: 'Registrar' }))

  expect(screen.getByRole('alert')).toHaveTextContent('Preencha o campo Preço.')
  // Only the lookups were asked for: wallet names and the ticker list.
  const lookups = ['/api/wallets', '/api/tickers']
  expect(api.requests.filter((r) => !lookups.includes(new URL(r.url).pathname))).toHaveLength(0)
})

test("the API's refusal is shown in Portuguese and the form stays open", async () => {
  fakeApi({
    'POST /operations': {
      status: 422,
      body: {
        detail: {
          code: 'INSUFFICIENT_POSITION',
          message: 'x',
          ticker: 'PETR4',
          available: '50',
          requested: '100',
        },
      },
    },
  })
  const onClose = vi.fn()
  renderWithApp(<OperationForm onClose={onClose} />)
  const user = userEvent.setup()
  await user.click(screen.getByLabelText('Venda'))
  await user.type(screen.getByLabelText('Ticker'), 'PETR4')
  await user.type(screen.getByLabelText('Quantidade'), '100')
  await user.type(screen.getByLabelText('Preço unitário (R$)'), '30')
  await user.click(screen.getByRole('button', { name: 'Registrar' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Você tem 50 PETR4 nessa data e tentou vender 100.')
  expect(onClose).not.toHaveBeenCalled()
})

test('editing starts from the operation and saves with PUT', async () => {
  const api = fakeApi({
    'GET /operations': { body: OPERATIONS },
    'GET /stock-events': { body: [] },
    'PUT /operations/1': { body: operation({ fees: '9.90' }) },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: 'Editar operação #1' }))
  const dialog = screen.getByRole('dialog', { name: 'Editar operação #1' })
  expect(within(dialog).getByLabelText('Quantidade')).toHaveValue('100')
  expect(within(dialog).getByLabelText('Taxas (R$)')).toHaveValue('4,9')

  await user.clear(within(dialog).getByLabelText('Taxas (R$)'))
  await user.type(within(dialog).getByLabelText('Taxas (R$)'), '9,90')
  await user.click(within(dialog).getByRole('button', { name: 'Salvar alterações' }))

  await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await api.sent('PUT /operations/1')).toEqual([
    expect.objectContaining({ ticker: 'PETR4', quantity: '100', price: '30', fees: '9.90' }),
  ])
})

test('deleting asks first, then refetches', async () => {
  const api = fakeApi({
    'GET /operations': { body: OPERATIONS },
    'GET /stock-events': { body: [] },
    'DELETE /operations/2': { status: 204 },
  })
  renderWithApp(<OperationsPage />)

  await userEvent.click(await screen.findByRole('button', { name: 'Apagar operação #2' }))

  const dialog = screen.getByRole('dialog', { name: 'Apagar operação?' })
  expect(dialog).toHaveTextContent('Venda de 10 VALE3 em 01/04/2026')
  expect(api.requests.some((r) => r.method === 'DELETE')).toBe(false) // nothing gone before the answer
  await userEvent.click(within(dialog).getByRole('button', { name: 'Apagar' }))
  await vi.waitFor(() => expect(api.requests.filter((r) => r.method === 'GET' && r.url.endsWith('/operations'))).toHaveLength(2))
})

test('a refused delete explains why', async () => {
  fakeApi({
    'GET /operations': { body: OPERATIONS },
    'GET /stock-events': { body: [] },
    'DELETE /operations/1': {
      status: 409,
      body: { detail: { code: 'DELETE_BREAKS_LATER_SALE', message: 'x', ticker: 'PETR4' } },
    },
  })
  renderWithApp(<OperationsPage />)

  await userEvent.click(await screen.findByRole('button', { name: 'Apagar operação #1' }))
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Apagar' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Não foi possível apagar: Apagar essa operação deixaria uma venda posterior de PETR4',
  )
  vi.restoreAllMocks()
})

test("the price fills in with the ticker's close on the operation's day", async () => {
  const api = fakeApi({
    'GET /prices/VALE3': { body: { ticker: 'VALE3', date: '2026-03-06', price: '61.40', source: 'CLOSE' } },
    'POST /operations': { status: 201, body: operation() },
  })
  const onClose = vi.fn()
  renderWithApp(<OperationForm onClose={onClose} />)
  const user = userEvent.setup()

  await user.clear(screen.getByLabelText('Data'))
  await user.type(screen.getByLabelText('Data'), '2026-03-08') // a Sunday: Friday's close
  await user.type(screen.getByLabelText('Ticker'), 'vale3')

  expect(await screen.findByDisplayValue('61,40')).toBe(screen.getByLabelText(/^Preço unitário/))
  expect(screen.getByText('Fechamento de 06/03/2026.')).toBeInTheDocument()
  const asked = api.requests.find((r) => r.url.includes('/prices/'))!
  expect(new URL(asked.url).searchParams.get('date')).toBe('2026-03-08')

  await user.type(screen.getByLabelText('Quantidade'), '10')
  await user.click(screen.getByRole('button', { name: 'Registrar' }))
  await vi.waitFor(() => expect(onClose).toHaveBeenCalled())
  expect((await api.sent('POST /operations'))[0].price).toBe('61.40')
})

test('typing a date asks for the price once, not on every keystroke', async () => {
  const api = fakeApi({
    'GET /prices/RAIL3': (request) => {
      const day = new URL(request.url).searchParams.get('date')
      return { body: { ticker: 'RAIL3', date: day, price: day === '2025-05-10' ? '17.85' : '14.70', source: 'CLOSE' } }
    },
  })
  renderWithApp(<OperationForm onClose={vi.fn()} />)
  await userEvent.type(screen.getByLabelText('Ticker'), 'RAIL3')
  await screen.findByDisplayValue('14,70') // today's, before the date is changed
  api.requests.length = 0

  // What Chrome emits while 10/05/2025 is typed over the date, segment by
  // segment: the year passes through 0002, 0020 and 0202 on its way.
  const date = screen.getByLabelText('Data')
  for (const value of ['2026-11-10', '2026-05-10', '0002-05-10', '0020-05-10', '0202-05-10', '2025-05-10']) {
    fireEvent.change(date, { target: { value } })
  }

  expect(await screen.findByDisplayValue('17,85')).toBe(screen.getByLabelText(/^Preço unitário/))
  const asked = api.requests.filter((r) => r.url.includes('/prices/'))
  expect(asked.map((r) => new URL(r.url).searchParams.get('date'))).toEqual(['2025-05-10'])
})

test('a typed price wins over the suggestion, which can be brought back', async () => {
  fakeApi({ 'GET /prices/PETR4': { body: { ticker: 'PETR4', date: '2026-11-14', price: '38.00', source: 'QUOTE' } } })
  renderWithApp(<OperationForm onClose={() => {}} />)
  const user = userEvent.setup()

  await user.type(screen.getByLabelText('Ticker'), 'PETR4')
  const price = screen.getByLabelText(/^Preço unitário/)
  await vi.waitFor(() => expect(price).toHaveValue('38,00'))
  expect(screen.getByText('Cotação atual. Confira o preço pago.')).toBeInTheDocument()

  await user.clear(price)
  await user.type(price, '37,9')
  expect(price).toHaveValue('37,9')
  await user.click(screen.getByRole('button', { name: 'Usar a cotação da data' }))
  expect(price).toHaveValue('38,00')
})

test('without a price for that day, the user is asked to type it', async () => {
  fakeApi({ 'GET /prices/XPTO3': { status: 404, body: { detail: { code: 'PRICE_NOT_FOUND', message: 'x' } } } })
  renderWithApp(<OperationForm onClose={() => {}} />)
  await userEvent.type(screen.getByLabelText('Ticker'), 'XPTO3')
  expect(await screen.findByText('Sem cotação para essa data: digite o preço.')).toBeInTheDocument()
  expect(screen.getByLabelText(/^Preço unitário/)).toHaveValue('')
})

test('editing keeps the price the operation was made at', async () => {
  const api = fakeApi({})
  renderWithApp(<OperationForm operation={operation()} onClose={() => {}} />)
  expect(screen.getByLabelText(/^Preço unitário/)).toHaveValue('30')
  await new Promise((r) => setTimeout(r, 500)) // past the debounce
  expect(api.requests.filter((r) => new URL(r.url).pathname.startsWith('/api/prices'))).toHaveLength(0)
})

test("editing with a new date follows that day's close, unless a price was typed", async () => {
  const api = fakeApi({
    'GET /prices/PETR4': (request) => {
      const day = new URL(request.url).searchParams.get('date')
      return { body: { ticker: 'PETR4', date: day, price: day === '2026-03-10' ? '42.93' : '41.00', source: 'CLOSE' } }
    },
  })
  renderWithApp(<OperationForm operation={operation()} onClose={() => {}} />)
  const user = userEvent.setup()
  const price = screen.getByLabelText(/^Preço unitário/)
  expect(price).toHaveValue('30')

  await user.clear(screen.getByLabelText('Data'))
  await user.type(screen.getByLabelText('Data'), '2026-03-10')
  await vi.waitFor(() => expect(price).toHaveValue('42,93'))
  expect(api.requests.some((r) => r.url.includes('date=2026-03-10'))).toBe(true)

  // Typed by hand: another date no longer replaces it.
  await user.clear(price)
  await user.type(price, '42,50')
  await user.clear(screen.getByLabelText('Data'))
  await user.type(screen.getByLabelText('Data'), '2026-03-11')
  await new Promise((r) => setTimeout(r, 500))
  expect(price).toHaveValue('42,50')
})

const WALLETS = [wallet(), wallet({ id: 4, name: 'Viagem' })]

test('suggests B3 tickers as the ticker is typed, picked by keyboard or mouse', async () => {
  fakeApi({ 'GET /tickers': { body: ['ABEV3', 'BBAS3', 'BBDC3', 'BBDC4', 'PETR3', 'PETR4', 'VBBR3'] } })
  renderWithApp(<OperationForm onClose={() => {}} />)
  const user = userEvent.setup()
  const field = screen.getByRole('combobox', { name: 'Ticker' })
  const options = () => {
    const list = screen.queryByRole('listbox')
    return list ? within(list).getAllByRole('option').map((o) => o.textContent) : []
  }

  await user.type(field, 'bb')
  // Starting with it first, then containing it.
  await vi.waitFor(() => expect(options()).toEqual(['BBAS3', 'BBDC3', 'BBDC4', 'VBBR3']))
  await user.keyboard('{ArrowDown}{ArrowDown}{Enter}')
  expect(field).toHaveValue('BBDC4')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()

  await user.clear(field)
  await user.type(field, 'pet')
  await user.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'PETR3' }))
  expect(field).toHaveValue('PETR3')

  await user.type(field, 'x')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument() // nothing matches: free typing
})

test('shows where a new operation goes', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS } })
  const { unmount } = renderWithApp(<OperationForm onClose={() => {}} />, { wallet: 3 })
  expect(await screen.findByText('Carteira: Aposentadoria')).toBeInTheDocument()
  unmount()
  renderWithApp(<OperationForm onClose={() => {}} />)
  expect(screen.getByText('Carteira: Geral')).toBeInTheDocument()
})

test('moves the checked operations', async () => {
  const api = fakeApi({
    'GET /operations': { body: [operation({ wallet_id: 4 }), operation({ id: 2, wallet_id: 4 })] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
    'POST /operations/move': { body: [] },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('checkbox', { name: 'Selecionar operação #1' }))
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar operação #2' }))
  const target = screen.getByLabelText('Mover para…')
  // Both are in Viagem: that bucket is not an option.
  expect(within(target).queryByRole('option', { name: 'Viagem' })).not.toBeInTheDocument()
  await user.selectOptions(target, 'Aposentadoria')

  await vi.waitFor(() => expect(api.requests.some((r) => r.url.endsWith('/operations/move'))).toBe(true))
  expect(await api.sent('POST /operations/move')).toEqual([{ ids: [1, 2], wallet_id: 3 }])
  await vi.waitFor(() => expect(screen.getByRole('checkbox', { name: 'Selecionar operação #1' })).not.toBeChecked())
})

test('moves checked fixed income along with the trades', async () => {
  const cdb = fixedIncome({ id: 7, wallet_id: 4, partial_redemptions: [{ id: 9, date: '2026-06-01', gross: '1000.00', iof: '0', ir: '20', net: '980' }] })
  const api = fakeApi({
    'GET /operations': { body: [operation({ wallet_id: 4 })] },
    'GET /fixed-income': { body: [cdb] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
    'POST /operations/move': { body: [] },
    'PUT /fixed-income/7/wallet': { body: cdb },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()

  // Every row of the investment has a box, checked together: it moves whole.
  const boxes = await screen.findAllByRole('checkbox', { name: 'Selecionar CDB Banco X' })
  expect(boxes).toHaveLength(2)
  await user.click(boxes[1])
  expect(boxes[0]).toBeChecked()
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar operação #1' }))
  await user.selectOptions(screen.getByLabelText('Mover para…'), 'Aposentadoria')

  expect(await api.sent('PUT /fixed-income/7/wallet')).toEqual([{ wallet_id: 3 }])
  expect(await api.sent('POST /operations/move')).toEqual([{ ids: [1], wallet_id: 3 }])
  await vi.waitFor(() => expect(screen.getAllByRole('checkbox', { name: 'Selecionar CDB Banco X' })[0]).not.toBeChecked())
})

test('checking rows swaps the tools for the selection bar', async () => {
  fakeApi({
    'GET /operations': { body: [operation(), operation({ id: 2 })] },
    'GET /fixed-income': { body: [fixedIncome({ id: 7 })] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()
  expect(await screen.findByLabelText('Ativo')).toBeInTheDocument()
  expect(screen.queryByLabelText('Mover para…')).not.toBeInTheDocument()

  await user.click(screen.getByRole('checkbox', { name: 'Selecionar operação #1' }))
  await user.click(screen.getByRole('checkbox', { name: 'Selecionar CDB Banco X' }))
  expect(screen.getByRole('status')).toHaveTextContent('2 selecionados')
  expect(screen.getByLabelText('Mover para…')).toBeInTheDocument()
  expect(screen.queryByLabelText('Ativo')).not.toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Limpar seleção' }))
  expect(screen.getByRole('checkbox', { name: 'Selecionar operação #1' })).not.toBeChecked()
  expect(screen.getByLabelText('Ativo')).toBeInTheDocument()
})

test('fixed income is deleted from its row, like a trade', async () => {
  const api = fakeApi({
    'GET /operations': { body: [] },
    'GET /fixed-income': { body: [fixedIncome({ id: 7 })] },
    'GET /stock-events': { body: [] },
    'DELETE /fixed-income/7': { status: 204 },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: 'Apagar CDB Banco X' }))
  await user.click(within(screen.getByRole('dialog', { name: 'Apagar aplicação?' })).getByRole('button', { name: 'Apagar' }))
  await vi.waitFor(() => expect(api.requests.some((r) => r.method === 'DELETE' && r.url.endsWith('/fixed-income/7'))).toBe(true))
})

test('moves fixed income alone', async () => {
  const api = fakeApi({
    'GET /operations': { body: [] },
    'GET /fixed-income': { body: [fixedIncome({ id: 7 })] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
    'PUT /fixed-income/7/wallet': { body: fixedIncome({ id: 7 }) },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('checkbox', { name: 'Selecionar CDB Banco X' }))
  await user.selectOptions(screen.getByLabelText('Mover para…'), 'Viagem')
  expect(await api.sent('PUT /fixed-income/7/wallet')).toEqual([{ wallet_id: 4 }])
  expect(api.requests.some((r) => r.url.endsWith('/operations/move'))).toBe(false)
})

test('shows the wallet column only under Geral', async () => {
  fakeApi({
    'GET /operations': { body: [operation({ wallet_id: 4 })] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
  })
  const { unmount } = renderWithApp(<OperationsPage />)
  const table = await screen.findByRole('table', { name: 'Operações' })
  expect(within(table).getByRole('columnheader', { name: 'Carteira' })).toBeInTheDocument()
  expect(await within(table).findByRole('cell', { name: 'Viagem' })).toBeInTheDocument()
  unmount()

  renderWithApp(<OperationsPage />, { wallet: 4 })
  const inWallet = await screen.findByRole('table', { name: 'Operações' })
  expect(within(inWallet).queryByRole('columnheader', { name: 'Carteira' })).not.toBeInTheDocument()
})


const TESOURO = treasury({
  id: 5,
  quantity: '2',
  unit_price: '2300.00',
  held: '1.5',
  sales: [
    { id: 8, date: '2026-03-02', quantity: '0.5', unit_price: '2400.00', gross: '1200.00', custody: '1.00', iof: '0', ir: '20', net: '1179' },
  ],
})

test('Tesouro joins the history: the purchase and each sale, with units and price', async () => {
  fakeApi({ 'GET /operations': { body: OPERATIONS }, 'GET /treasury': { body: [TESOURO] }, 'GET /stock-events': { body: [] } })
  renderWithApp(<OperationsPage />)
  const metric = (label: string) => screen.getByText(label, { selector: '.metric-label' }).parentElement!

  expect(await screen.findByRole('row', { name: /Compra.*Tesouro IPCA\+ 2035/ })).toHaveTextContent(
    '02/06/2025CompraTesouro IPCA+ 2035 Tesouro2R$ 2.300,00—R$ 4.600,00',
  )
  expect(screen.getByRole('row', { name: /Venda.*Tesouro IPCA\+ 2035/ })).toHaveTextContent(
    '02/03/2026VendaTesouro IPCA+ 2035 Tesouro0,5R$ 2.400,00—R$ 1.200,00',
  )

  await userEvent.selectOptions(screen.getByLabelText('Ativo'), 'Tesouro IPCA+ 2035')
  expect(metric('Total comprado')).toHaveTextContent('R$ 4.600,00')
  expect(metric('Total vendido')).toHaveTextContent('R$ 1.200,00')
})

test('a Tesouro purchase can be deleted and moved from the history', async () => {
  const api = fakeApi({
    'GET /operations': { body: [] },
    'GET /treasury': { body: [TESOURO] },
    'GET /wallets': { body: WALLETS },
    'GET /stock-events': { body: [] },
    'PUT /treasury/5/wallet': { body: TESOURO },
    'DELETE /treasury/5': { status: 204 },
    'GET /treasury/titles': { body: [] },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()

  const boxes = await screen.findAllByRole('checkbox', { name: 'Selecionar Tesouro IPCA+ 2035' })
  expect(boxes).toHaveLength(2) // purchase and sale move together
  await user.click(boxes[0])
  await user.selectOptions(screen.getByLabelText('Mover para…'), 'Aposentadoria')
  expect(await api.sent('PUT /treasury/5/wallet')).toEqual([{ wallet_id: 3 }])

  await user.click(screen.getByRole('button', { name: 'Editar Tesouro IPCA+ 2035' }))
  expect(screen.getByRole('dialog', { name: 'Editar Tesouro IPCA+ 2035' })).toBeInTheDocument()
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }))

  await user.click(screen.getByRole('button', { name: 'Apagar Tesouro IPCA+ 2035' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Apagar' }))
  await expect.poll(() => api.requests.some((r) => r.method === 'DELETE')).toBe(true)
})


test('a Tesouro sale can be undone from the history', async () => {
  const api = fakeApi({
    'GET /operations': { body: [] },
    'GET /treasury': { body: [TESOURO] },
    'GET /stock-events': { body: [] },
    'DELETE /treasury/5/sales/8': { body: TESOURO },
  })
  renderWithApp(<OperationsPage />)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Desfazer venda de Tesouro IPCA+ 2035' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Desfazer venda' }))
  await expect.poll(() => api.requests.some((r) => r.method === 'DELETE' && r.url.endsWith('/treasury/5/sales/8'))).toBe(true)
})

test('Tesouro semiannual interest joins the history as money out, gross, with nothing to edit', async () => {
  const withCoupon = treasury({
    ...TESOURO,
    kind: 'IPCA_JS',
    label: 'Tesouro IPCA+ com Juros Semestrais 2035',
    coupons: [{ date: '2026-05-15', quantity: '1.5', gross: '45.00', ir: '7.88', net: '37.12', estimated: false }],
  })
  fakeApi({ 'GET /operations': { body: [] }, 'GET /treasury': { body: [withCoupon] }, 'GET /stock-events': { body: [] } })
  renderWithApp(<OperationsPage />)
  const metric = (label: string) => screen.getByText(label, { selector: '.metric-label' }).parentElement!

  const row = await screen.findByRole('row', { name: /15\/05\/2026/ })
  expect(row).toHaveTextContent('Juros')
  expect(row).toHaveTextContent('15/05/2026')
  expect(row).toHaveTextContent('1,5')
  expect(row).toHaveTextContent('R$ 45,00')
  expect(within(row).queryByRole('button')).not.toBeInTheDocument()
  expect(metric('Total vendido')).toHaveTextContent('R$ 1.245,00') // the sale and the coupon
})
