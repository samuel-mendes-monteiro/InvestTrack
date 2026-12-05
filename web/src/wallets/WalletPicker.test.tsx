import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { toApiError } from '../api/errors'
import { useCreateOperation, usePortfolio, useWalletNames } from '../api/queries'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { portfolio } from '../test/samples'
import { WalletPicker } from './WalletPicker'
import { selectWallet, useSelectedWallet } from './selection'

const WALLETS = [
  { id: 3, name: 'Aposentadoria', goal_amount: null, goal_month: null, current: '0.00', left: null, progress: null, months_left: null, reached: false, past_deadline: false },
  { id: 4, name: 'Viagem', goal_amount: null, goal_month: null, current: '0.00', left: null, progress: null, months_left: null, reached: false, past_deadline: false },
]

function Harness({ onManage = () => {} }: { onManage?: () => void }) {
  const selected = useSelectedWallet()
  usePortfolio()
  const create = useCreateOperation()
  return (
    <>
      <WalletPicker onManage={onManage} />
      <output aria-label="selecionada">{String(selected)}</output>
      <button
        onClick={() =>
          create.mutate({ ticker: 'PETR4', op_type: 'BUY', asset_type: 'STOCK', date: '2026-03-10', quantity: '1', price: '30', fees: '0' })
        }
      >
        criar
      </button>
    </>
  )
}

/** The picker's button, named after the wallet it shows. */
const picker = (name: string) => screen.getByRole('button', { name: `Carteira: ${name}` })

/** Open the picker (showing `from`) and click one of its choices. */
async function choose(choice: string, from?: string) {
  const button = from ? await screen.findByRole('button', { name: `Carteira: ${from}` }) : await screen.findByRole('button', { name: /^Carteira:/ })
  await userEvent.click(button)
  await userEvent.click(await screen.findByRole('button', { name: choice }))
}

const query = (r: Request) => new URL(r.url).searchParams.get('wallet')
const portfolioCalls = (api: { requests: Request[] }) =>
  api.requests.filter((r) => new URL(r.url).pathname === '/api/portfolio')

test('sends the selected wallet and keeps caches apart', async () => {
  const api = fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<Harness />)
  await waitFor(() => expect(portfolioCalls(api)).toHaveLength(1))
  expect(query(portfolioCalls(api)[0])).toBeNull()

  await choose('Aposentadoria')
  await waitFor(() => expect(portfolioCalls(api)).toHaveLength(2))
  expect(query(portfolioCalls(api)[1])).toBe('3')
  expect(picker('Aposentadoria')).toHaveAttribute('aria-expanded', 'false') // choosing closes it

  await choose('Geral')
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('null')
  // Geral's cache is its own: whatever it asks again carries no wallet.
  await waitFor(() => expect(portfolioCalls(api).length).toBeGreaterThanOrEqual(2))
  expect(query(portfolioCalls(api).at(-1)!)).toBeNull()
})

test('asks only for the names, without valuing the wallets', async () => {
  const api = fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<Harness />)
  await userEvent.click(await screen.findByRole('button', { name: /^Carteira:/ }))
  await screen.findByRole('button', { name: 'Viagem' })
  const lists = api.requests.filter((r) => new URL(r.url).pathname === '/api/wallets')
  expect(lists.length).toBeGreaterThan(0)
  for (const r of lists) expect(new URL(r.url).searchParams.get('progress')).toBe('false')
})

test('falls back to Geral when the saved wallet is gone', async () => {
  fakeApi({ 'GET /wallets': { body: [] }, 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<Harness />, { wallet: 9 })
  await waitFor(() => expect(screen.getByLabelText('selecionada')).toHaveTextContent('null'))
})

test('"Gerenciar carteiras…" asks to manage and keeps the selection', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  let managed = 0
  renderWithApp(<Harness onManage={() => managed++} />, { wallet: 3 })
  await choose('Gerenciar carteiras…', 'Aposentadoria')
  expect(managed).toBe(1)
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('3')
  expect(picker('Aposentadoria')).toHaveAttribute('aria-expanded', 'false')
})

test('creates operations in the selected wallet', async () => {
  const api = fakeApi({
    'GET /wallets': { body: WALLETS },
    'GET /portfolio': { body: portfolio([]) },
    'POST /operations': { status: 201, body: {} },
  })
  renderWithApp(<Harness />, { wallet: 3 })
  await screen.findByRole('button', { name: /^Carteira: Aposentadoria/ })
  await userEvent.click(screen.getByRole('button', { name: 'criar' }))
  await waitFor(() => expect(api.requests.some((r) => r.method === 'POST')).toBe(true))
  expect((await api.sent('POST /operations'))[0].wallet_id).toBe(3)
})

function Names() {
  useWalletNames() // the wallet names the error messages look up
  return null
}

test('says where the missing shares are', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS } })
  renderWithApp(<Names />)
  await waitFor(() => expect(toApiError(409, { detail: { code: 'INSUFFICIENT_POSITION', message: 'x', ticker: 'PETR4', available: '40', requested: '100', elsewhere: [{ wallet_id: 3, quantity: '60' }] } }).message).toContain('60 estão na carteira Aposentadoria'))
  const geral = toApiError(409, { detail: { code: 'INSUFFICIENT_POSITION', message: 'x', ticker: 'PETR4', available: '40', requested: '100', elsewhere: [{ wallet_id: null, quantity: '5' }] } })
  expect(geral.message).toContain('5 estão na carteira Geral')
})

test('translates the wallet errors', () => {
  const msg = (code: string) => toApiError(422, { detail: { code, message: 'x' } }).message
  expect(msg('WALLET_NOT_FOUND')).toBe('Carteira não encontrada.')
  expect(msg('WALLET_NAME_TAKEN')).toBe('Já existe uma carteira com esse nome.')
  expect(msg('INVALID_GOAL')).toBe('A meta precisa de valor e mês, e o valor deve ser maior que zero.')
  expect(msg('INVALID_WALLET')).toBe('Dê um nome à carteira.')
})

test('keeps a freshly created wallet selected while the list refetches', async () => {
  let calls = 0
  fakeApi({
    'GET /wallets': async () => {
      calls++
      if (calls > 1) await new Promise((r) => setTimeout(r, 50)) // the refetch after the create is slow
      return { body: calls > 1 ? [...WALLETS, { ...WALLETS[1], id: 9, name: 'Nova' }] : WALLETS }
    },
    'GET /portfolio': { body: portfolio([]) },
  })
  const { client } = renderWithApp(<Harness />)
  await screen.findByRole('button', { name: /^Carteira: Geral/ })
  await waitFor(() => expect(calls).toBe(1))

  act(() => {
    void client.invalidateQueries({ queryKey: ['wallets'] }) // what creating a wallet does
    selectWallet(9) // and the new wallet is picked before the list knows it
  })
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('9')
  await screen.findByRole('button', { name: /^Carteira: Nova/ })
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('9')
})

test('the panel works from the keyboard', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  const user = userEvent.setup()
  renderWithApp(<Harness />)
  const button = await screen.findByRole('button', { name: 'Carteira: Geral' })
  await user.tab()
  expect(button).toHaveFocus()
  await user.keyboard('{Enter}')
  expect(button).toHaveAttribute('aria-expanded', 'true')
  await user.tab()
  expect(screen.getByRole('button', { name: 'Geral' })).toHaveFocus()
  await user.keyboard('{Escape}')
  expect(button).toHaveAttribute('aria-expanded', 'false')
  expect(button).toHaveFocus()
})

test('marks the selected wallet', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<Harness />, { wallet: 4 })
  await userEvent.click(await screen.findByRole('button', { name: 'Carteira: Viagem' }))
  expect(screen.getByRole('button', { name: 'Viagem' })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', { name: 'Geral' })).toHaveAttribute('aria-pressed', 'false')
})

test('a click outside closes the panel', async () => {
  fakeApi({ 'GET /wallets': { body: WALLETS }, 'GET /portfolio': { body: portfolio([]) } })
  renderWithApp(<Harness />)
  const button = await screen.findByRole('button', { name: 'Carteira: Geral' })
  await userEvent.click(button)
  await userEvent.click(screen.getByLabelText('selecionada'))
  expect(button).toHaveAttribute('aria-expanded', 'false')
})
