import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { toggleHideValues } from '../privacy'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { fixedIncome, operation, performance, portfolio, position, wallet } from '../test/samples'
import { PortfolioPage } from './PortfolioPage'

function metric(label: string) {
  return screen.getByText(label, { selector: '.metric-label' }).parentElement!
}

test('shows the totals, with fixed income added to the net worth exactly', async () => {
  fakeApi({
    'GET /portfolio': {
      body: portfolio([position()], { current_value: '3300.10', fixed_income: '0.20', income_pending: '12.00' }),
    },
  })
  renderWithApp(<PortfolioPage />)

  expect(await screen.findByText('Patrimônio')).toBeInTheDocument()
  expect(metric('Patrimônio')).toHaveTextContent('R$ 3.300,30')
  expect(metric('Resultado em ações')).toHaveTextContent('R$ 300,00+10,00%')
  expect(metric('Proventos')).toHaveTextContent('R$ 12,00 a receber')
})

test('hiding values swaps amounts and share counts for dots, and keeps the percentages', async () => {
  fakeApi({ 'GET /portfolio': { body: portfolio([position()]) } })
  renderWithApp(<PortfolioPage />)
  const table = await screen.findByRole('table', { name: 'Posições' })

  act(() => toggleHideValues())
  try {
    expect(metric('Resultado em ações')).toHaveTextContent('R$ •••••+10,00%')
    const row = within(table).getByRole('row', { name: /PETR4/ })
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toContain('R$ ••••• +10,00%')
    expect(table).not.toHaveTextContent('3.300')
    expect(table).not.toHaveTextContent('100')
  } finally {
    act(() => toggleHideValues()) // a module-level preference: leave it as the next test expects
  }
})

test('lists open positions only', async () => {
  fakeApi({
    'GET /portfolio': {
      body: portfolio([position(), position({ ticker: 'VALE3', quantity: '0E-8', current_value: '0.00' })]),
    },
  })
  renderWithApp(<PortfolioPage />)

  const table = await screen.findByRole('table', { name: 'Posições' })
  const row = within(table).getByRole('row', { name: /PETR4/ })
  expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual([
    '100',
    'R$ 30,00',
    'R$ 33,00',
    'R$ 3.000,00',
    'R$ 3.300,00',
    'R$ 300,00 +10,00%',
    'R$ 45,10',
  ])
  expect(within(table).queryByRole('row', { name: /VALE3/ })).not.toBeInTheDocument()
})

test('warns when a quote is missing or stale', async () => {
  fakeApi({
    'GET /portfolio': {
      body: portfolio(
        [
          position({ ticker: 'XPTO3', current_price: null, current_value: null, result: null, result_pct: null }),
          position({ price_stale: true }),
        ],
        { current_value: null },
      ),
    },
  })
  renderWithApp(<PortfolioPage />)

  expect(await screen.findByText(/Sem cotação para XPTO3/)).toBeInTheDocument()
  expect(screen.getByText(/último preço conhecido: PETR4/)).toBeInTheDocument()
  expect(metric('Patrimônio')).toHaveTextContent('—')
})

test('groups the smallest slices of the distribution as "Outros"', async () => {
  const many = Array.from({ length: 12 }, (_, i) =>
    position({ ticker: `TICK${i + 10}`, current_value: `${(i + 1) * 100}.10` }),
  )
  fakeApi({ 'GET /portfolio': { body: portfolio(many) } })
  renderWithApp(<PortfolioPage />)

  // 7 biggest with their own color, then the 5 smallest (100.10 + … + 500.10).
  expect(await screen.findByText('Outros (5)')).toBeInTheDocument()
  const legend = screen.getByRole('table', { name: 'Distribuição' })
  expect(within(legend).getByRole('row', { name: /Outros/ })).toHaveTextContent('R$ 1.500,50')
  expect(within(legend).getAllByRole('row')).toHaveLength(8)
})

test('a new account sees the ways to start, each opening its dialog', async () => {
  fakeApi({ 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<PortfolioPage />)
  const user = userEvent.setup()

  expect(await screen.findByRole('heading', { name: 'Bem-vindo ao InvestTrack' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /Como importar o histórico da B3/ })).toHaveAttribute(
    'href',
    '/ajuda/importar-b3',
  )

  await user.click(screen.getByRole('button', { name: /Adicionar renda fixa/ }))
  const dialog = screen.getByRole('dialog', { name: 'Nova operação' })
  expect(within(dialog).getByRole('button', { name: 'Renda fixa' })).toHaveAttribute('aria-pressed', 'true')
  await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }))

  await user.click(screen.getByRole('button', { name: /Registrar uma compra/ }))
  expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Bolsa' })).toHaveAttribute('aria-pressed', 'true')
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }))

  await user.click(screen.getByRole('button', { name: /Importar o extrato da B3/ }))
  expect(screen.getByRole('dialog')).toBeInTheDocument()
})

test('an empty wallet offers to bring assets from Geral instead of the B3 import', async () => {
  const api = fakeApi({
    'GET /portfolio': { body: portfolio([]) },
    'GET /wallets': { body: [wallet()] },
    'GET /operations': {
      body: [
        operation({ id: 1, ticker: 'ITUB4' }),
        operation({ id: 2, ticker: 'ITUB4' }),
        operation({ id: 3, ticker: 'PETR4' }),
        operation({ id: 4, ticker: 'VALE3', wallet_id: 9 }), // in another wallet: not offered
      ],
    },
    'GET /fixed-income': { body: [fixedIncome({ id: 7, name: 'CDB Itaú' })] },
    'POST /operations/move': { body: [] },
    'PUT /fixed-income/7/wallet': { body: fixedIncome({ id: 7 }) },
  })
  renderWithApp(<PortfolioPage />, { wallet: 3 })
  const user = userEvent.setup()

  await user.click(await screen.findByRole('button', { name: /Trazer da Geral/ }))
  expect(screen.queryByRole('button', { name: /Importar o extrato da B3/ })).not.toBeInTheDocument()
  const dialog = screen.getByRole('dialog', { name: 'Trazer da Geral para Aposentadoria' })
  const list = await within(dialog).findByRole('list', { name: 'Ativos na Geral' })
  expect(within(list).getAllByRole('checkbox')).toHaveLength(3) // CDB Itaú, ITUB4, PETR4
  expect(list).toHaveTextContent('ITUB42 operações')

  await user.click(within(list).getByRole('checkbox', { name: /ITUB4/ }))
  await user.click(within(list).getByRole('checkbox', { name: /CDB Itaú/ }))
  await user.click(within(dialog).getByRole('button', { name: 'Mover 2 ativos' }))

  expect(await api.sent('POST /operations/move')).toEqual([{ ids: [1, 2], wallet_id: 3 }])
  expect(await api.sent('PUT /fixed-income/7/wallet')).toEqual([{ wallet_id: 3 }])
})

test('an empty wallet in an empty account still starts with the B3 import', async () => {
  fakeApi({
    'GET /portfolio': { body: portfolio([]) },
    'GET /wallets': { body: [wallet()] },
    'GET /operations': { body: [] },
    'GET /fixed-income': { body: [] },
  })
  renderWithApp(<PortfolioPage />, { wallet: 3 })
  expect(await screen.findByRole('button', { name: /Importar o extrato da B3/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Trazer da Geral/ })).not.toBeInTheDocument()
})

test('also charts the return, linking to the Rentabilidade page', async () => {
  fakeApi({
    'GET /portfolio': { body: portfolio([position()]) },
    'GET /performance': { body: performance() },
  })
  renderWithApp(<PortfolioPage />)

  const chart = await screen.findByRole('region', { name: 'Rentabilidade acumulada' })
  expect(within(chart).getByText('+45,10%', { selector: '.chart-figure' })).toBeInTheDocument()
  expect(within(chart).getByRole('link', { name: /Ver CDI, Ibovespa/ })).toHaveAttribute('href', '/rentabilidade')
})

test('while history downloads, the return chart shows its progress instead of a partial curve', async () => {
  let calls = 0
  fakeApi({
    'GET /portfolio': { body: portfolio([position()]) },
    'GET /performance': () => {
      calls += 1
      // First answer: only part of the history is stored, so the numbers are wrong.
      return { body: calls === 1 ? performance({ syncing: true, progress: 0.4, twr_price: '3.1' }) : performance() }
    },
  })
  renderWithApp(<PortfolioPage />)

  const bar = await screen.findByRole('progressbar', { name: 'Baixando o histórico… 40%' })
  expect(bar).toHaveAttribute('aria-valuenow', '40')
  expect(screen.queryByText('+3,10%')).not.toBeInTheDocument()

  const chart = await screen.findByRole('region', { name: 'Rentabilidade acumulada' }, { timeout: 8000 })
  expect(within(chart).getByText('+45,10%', { selector: '.chart-figure' })).toBeInTheDocument()
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
}, 10000)

test('while fixed income is being valued, the net worth waits instead of being wrong', async () => {
  let calls = 0
  fakeApi({
    'GET /portfolio': () => {
      calls += 1
      // First answer: the CDI history is still downloading, the investment has no value yet.
      return calls === 1
        ? { body: { ...portfolio([position()], { fixed_income: null }), syncing: true } }
        : { body: portfolio([position()], { fixed_income: '1020.10' }) }
    },
  })
  renderWithApp(<PortfolioPage />)

  expect(await screen.findByRole('status')).toHaveTextContent('Atualizando a renda fixa')
  expect(metric('Patrimônio')).toHaveTextContent('—')

  // Asks again by itself: no reload needed.
  await vi.waitFor(() => expect(metric('Patrimônio')).toHaveTextContent('R$ 4.320,10'), { timeout: 8000 })
  expect(screen.queryByText(/Atualizando a renda fixa/)).not.toBeInTheDocument()
}, 10000)

test('Tesouro is in the net worth, apart from fixed income', async () => {
  fakeApi({
    'GET /portfolio': { body: portfolio([position()], { current_value: '3300.00', fixed_income: '1000.00', treasury: '500.10' }) },
  })
  renderWithApp(<PortfolioPage />)
  expect(await screen.findByText('Patrimônio')).toBeInTheDocument()
  expect(metric('Patrimônio')).toHaveTextContent('R$ 4.800,10')
  expect(metric('Patrimônio')).toHaveTextContent('R$ 1.000,00 em renda fixa · R$ 500,10 no Tesouro')
})

test('only Tesouro is enough to show the portfolio', async () => {
  fakeApi({ 'GET /portfolio': { body: portfolio([], { current_value: '0.00', fixed_income: '0.00', treasury: '500.00' }) } })
  renderWithApp(<PortfolioPage />)
  expect(await screen.findByText('Patrimônio')).toBeInTheDocument()
  expect(metric('Patrimônio')).toHaveTextContent('R$ 500,00')
})
