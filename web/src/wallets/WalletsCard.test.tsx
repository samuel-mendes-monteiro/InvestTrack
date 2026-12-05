import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { PortfolioPage } from '../portfolio/PortfolioPage'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { portfolio, position, wallet } from '../test/samples'
import { WalletsCard } from './WalletsCard'
import { selectWallet, useSelectedWallet } from './selection'

function Selected() {
  return <output aria-label="selecionada">{String(useSelectedWallet())}</output>
}

test('lists wallets with progress, time left and tags', async () => {
  fakeApi({
    'GET /wallets': {
      body: [
        wallet(),
        wallet({ id: 4, name: 'Viagem', goal_amount: '5000.00', goal_month: '2026-12-01', current: '6000.00', left: '0.00', progress: '120.00', months_left: 1, reached: true }),
        wallet({ id: 5, name: 'Reserva', goal_amount: '1000.00', goal_month: '2026-06-01', current: '100.00', left: '900.00', progress: '10.00', months_left: 0, past_deadline: true }),
        wallet({ id: 6, name: 'Livre', goal_amount: null, goal_month: null, current: '40000.00', left: null, progress: null, months_left: null }),
      ],
    },
  })
  renderWithApp(<WalletsCard />)

  const retirement = (await screen.findByRole('button', { name: /Aposentadoria/ })).closest('li')!
  expect(retirement).toHaveTextContent('50%')
  expect(retirement).toHaveTextContent('R$ 50.000,00 de R$ 100.000,00 · faltam R$ 50.000,00')
  expect(retirement).toHaveTextContent('até dez/2030 (49 meses)')
  expect(within(retirement).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50')

  const trip = screen.getByRole('button', { name: /Viagem/ }).closest('li')!
  expect(trip).toHaveTextContent('Meta atingida')
  expect(trip).toHaveTextContent('até dez/2026 (1 mês)')
  expect(within(trip).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100') // the bar stops at 100
  expect(trip).toHaveTextContent('120%') // the number itself may pass it

  const reserve = screen.getByRole('button', { name: /Reserva/ }).closest('li')!
  expect(reserve).toHaveTextContent('Prazo vencido')
  expect(reserve).toHaveTextContent('até jun/2026')

  expect(screen.getByRole('button', { name: /Livre/ }).closest('li')).toHaveTextContent('R$ 40.000,00 · sem meta')
})

test('asks again while a value is unknown', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    let calls = 0
    fakeApi({
      'GET /wallets': () => {
        calls++
        return { body: [wallet(calls === 1 ? { current: null, left: null, progress: null } : {})] }
      },
    })
    renderWithApp(<WalletsCard />)
    expect(await screen.findByText(/atualizando…/)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(await screen.findByText(/R\$ 50.000,00 de R\$ 100.000,00/)).toBeInTheDocument()
    expect(calls).toBe(2)
  } finally {
    vi.useRealTimers()
  }
})

test('shows "atualizando" when the value is unknown', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet({ current: null, left: null, progress: null })] } })
  renderWithApp(<WalletsCard />)
  expect(await screen.findByText(/atualizando…/)).toBeInTheDocument()
})

test('selects a wallet when clicked', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet()] } })
  renderWithApp(
    <>
      <WalletsCard />
      <Selected />
    </>,
  )
  await userEvent.click(await screen.findByRole('button', { name: /Aposentadoria/ }))
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('3')
})

test('hiding values hides the amounts and keeps the percentage', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet()] } })
  const { toggleHideValues } = await import('../privacy')
  toggleHideValues()
  try {
    renderWithApp(<WalletsCard />)
    const row = (await screen.findByRole('button', { name: /Aposentadoria/ })).closest('li')!
    expect(row).toHaveTextContent('50%')
    expect(row).not.toHaveTextContent('50.000')
  } finally {
    toggleHideValues()
  }
})

test('invites to create the first wallet', async () => {
  fakeApi({ 'GET /wallets': { body: [] } })
  renderWithApp(<WalletsCard />)
  await userEvent.click(await screen.findByRole('button', { name: 'Criar carteira' }))
  expect(await screen.findByRole('dialog', { name: 'Nova carteira' })).toBeInTheDocument()
})

test('Geral shows the wallets card, a wallet shows its goal', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet()] }, 'GET /portfolio': { body: portfolio([position()]) } })
  const { unmount } = renderWithApp(<PortfolioPage />)
  expect(await screen.findByRole('button', { name: /Aposentadoria/ })).toBeInTheDocument()
  unmount()

  renderWithApp(<PortfolioPage />, { wallet: 3 })
  const goal = await screen.findByRole('region', { name: 'Meta de Aposentadoria' })
  expect(goal).toHaveTextContent('R$ 50.000,00 de R$ 100.000,00 · faltam R$ 50.000,00')
  expect(screen.queryByRole('button', { name: /Aposentadoria/ })).not.toBeInTheDocument()
})

test('a wallet without goal offers to set one, on that wallet', async () => {
  fakeApi({
    'GET /wallets': { body: [wallet({ goal_amount: null, goal_month: null, left: null, progress: null, months_left: null })] },
    'GET /portfolio': { body: portfolio([position()]) },
  })
  renderWithApp(<PortfolioPage />, { wallet: 3 })
  expect(await screen.findByRole('region', { name: 'Meta de Aposentadoria' })).toHaveTextContent('R$ 50.000,00 · sem meta')
  await userEvent.click(await screen.findByRole('button', { name: 'Definir meta' }))
  expect(screen.getByRole('dialog', { name: 'Editar carteira' })).toBeInTheDocument()
  expect(screen.getByLabelText('Nome')).toHaveValue('Aposentadoria')
})

test('an empty wallet gets a welcome worded for it', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet()] }, 'GET /portfolio': { body: portfolio([], { fixed_income: '0.00' }) } })
  renderWithApp(<PortfolioPage />, { wallet: 3 })
  expect(await screen.findByRole('heading', { name: 'A carteira Aposentadoria ainda está vazia' })).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'Meta de Aposentadoria' })).toBeInTheDocument()
  selectWallet(null)
})

test('a wallet goal line keeps every fact, and hides the amounts on request', async () => {
  const trip = wallet({ name: 'Viagem', goal_amount: '5000.00', goal_month: '2026-12-01', current: '6000.00', left: '0.00', progress: '120.00', months_left: 1, reached: true })
  fakeApi({ 'GET /wallets': { body: [trip] }, 'GET /portfolio': { body: portfolio([position()]) } })
  const { unmount } = renderWithApp(<PortfolioPage />, { wallet: 3 })
  const goal = await screen.findByRole('region', { name: 'Meta de Viagem' })
  expect(goal).toHaveTextContent('120%')
  expect(goal).toHaveTextContent('R$ 6.000,00 de R$ 5.000,00')
  expect(goal).toHaveTextContent('Meta atingida')
  expect(goal).toHaveTextContent('até dez/2026 (1 mês)')
  expect(within(goal).getByRole('progressbar', { name: 'Progresso de Viagem' })).toHaveAttribute('aria-valuenow', '100')
  expect(within(goal).getByRole('button', { name: 'Editar meta' })).toBeInTheDocument()
  unmount()

  const { toggleHideValues } = await import('../privacy')
  toggleHideValues()
  try {
    renderWithApp(<PortfolioPage />, { wallet: 3 })
    const hidden = await screen.findByRole('region', { name: 'Meta de Viagem' })
    expect(hidden).toHaveTextContent('120%')
    expect(hidden).not.toHaveTextContent('6.000')
    expect(hidden).not.toHaveTextContent('5.000')
    expect(hidden).toHaveTextContent('•••••')
  } finally {
    toggleHideValues()
  }
})

test('the goal sits under the return chart, beside the Distribuição', async () => {
  fakeApi({ 'GET /wallets': { body: [wallet()] }, 'GET /portfolio': { body: portfolio([position()]) } })
  renderWithApp(<PortfolioPage />, { wallet: 3 })
  const goal = await screen.findByRole('region', { name: 'Meta de Aposentadoria' })
  const chart = screen.getByText('Rentabilidade acumulada')
  const distribution = screen.getByRole('heading', { name: 'Distribuição' })
  const follows = (a: Node, b: Node) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
  expect(follows(screen.getByText('Lucro realizado'), goal)).toBe(true)
  expect(follows(chart, goal)).toBe(true)
  expect(follows(goal, distribution)).toBe(true)
})
