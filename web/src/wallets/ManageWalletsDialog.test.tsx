import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { wallet } from '../test/samples'
import { ManageWalletsDialog } from './ManageWalletsDialog'
import { useSelectedWallet } from './selection'

function Selected() {
  return <output aria-label="selecionada">{String(useSelectedWallet())}</output>
}

const open = (wallets = [wallet()], options?: { wallet?: number | null }) => {
  const api = fakeApi({
    'GET /wallets': { body: wallets },
    'POST /wallets': { status: 201, body: wallet({ id: 9 }) },
    'PUT /wallets/3': { body: wallet() },
    'DELETE /wallets/3': { status: 204 },
  })
  renderWithApp(
    <>
      <ManageWalletsDialog onClose={() => {}} />
      <Selected />
    </>,
    options,
  )
  return api
}

test('creates a wallet with a goal', async () => {
  const api = open([])
  await userEvent.type(await screen.findByLabelText('Nome'), 'Casa')
  await userEvent.type(screen.getByLabelText('Meta (R$)'), '250.000,50')
  await userEvent.selectOptions(screen.getByLabelText('Mês'), 'dezembro')
  await userEvent.selectOptions(screen.getByLabelText('Ano'), '2030')
  await userEvent.click(screen.getByRole('button', { name: 'Criar carteira' }))
  await waitFor(() => expect(api.requests.some((r) => r.method === 'POST')).toBe(true))
  expect((await api.sent('POST /wallets'))[0]).toEqual({ name: 'Casa', goal_amount: '250000.50', goal_month: '2030-12-01' })
})

test('the name stops at the API limit of 40 characters', async () => {
  open([])
  expect(await screen.findByLabelText('Nome')).toHaveAttribute('maxLength', '40')
})

test('creates a wallet without goal', async () => {
  const api = open([])
  await userEvent.type(await screen.findByLabelText('Nome'), 'Casa')
  await userEvent.click(screen.getByRole('button', { name: 'Criar carteira' }))
  await waitFor(() => expect(api.requests.some((r) => r.method === 'POST')).toBe(true))
  expect((await api.sent('POST /wallets'))[0]).toEqual({ name: 'Casa', goal_amount: null, goal_month: null })
})

test('renames a wallet and changes its goal', async () => {
  const api = open()
  await userEvent.click(await screen.findByRole('button', { name: 'Editar Aposentadoria' }))
  expect(screen.getByLabelText('Meta (R$)')).toHaveValue('100.000,00')
  expect(screen.getByLabelText('Mês')).toHaveValue('12')
  expect(screen.getByLabelText('Ano')).toHaveValue('2030')
  const name = screen.getByLabelText('Nome')
  await userEvent.clear(name)
  await userEvent.type(name, 'Futuro')
  await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(api.requests.some((r) => r.method === 'PUT')).toBe(true))
  expect((await api.sent('PUT /wallets/3'))[0]).toEqual({ name: 'Futuro', goal_amount: '100000.00', goal_month: '2030-12-01' })
})

test('opens on the list; Nova carteira opens the form and Voltar goes back', async () => {
  open()
  expect(await screen.findByText('Aposentadoria')).toBeInTheDocument()
  expect(screen.queryByLabelText('Nome')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Nova carteira' }))
  expect(screen.getByRole('dialog', { name: 'Nova carteira' })).toBeInTheDocument()
  expect(screen.getByLabelText('Nome')).toHaveValue('')
  await userEvent.click(screen.getByRole('button', { name: 'Voltar' }))
  expect(screen.getByRole('dialog', { name: 'Carteiras' })).toBeInTheDocument()
  expect(screen.queryByLabelText('Nome')).not.toBeInTheDocument()
})

test('with no wallet yet it opens straight on the form', async () => {
  open([])
  expect(await screen.findByLabelText('Nome')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Voltar' })).not.toBeInTheDocument()
})

test('a deadline needs both the month and the year', async () => {
  const api = open([])
  await userEvent.type(await screen.findByLabelText('Nome'), 'Casa')
  await userEvent.type(screen.getByLabelText('Meta (R$)'), '1.000')
  await userEvent.selectOptions(screen.getByLabelText('Ano'), '2030')
  await userEvent.click(screen.getByRole('button', { name: 'Criar carteira' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Escolha o mês e o ano do prazo.')
  expect(await api.sent('POST /wallets')).toHaveLength(0)
})

test('says why the API refused', async () => {
  fakeApi({
    'GET /wallets': { body: [] },
    'POST /wallets': { status: 409, body: { detail: { code: 'WALLET_NAME_TAKEN', message: 'x' } } },
  })
  renderWithApp(<ManageWalletsDialog onClose={() => {}} />)
  await userEvent.type(await screen.findByLabelText('Nome'), 'Casa')
  await userEvent.click(screen.getByRole('button', { name: 'Criar carteira' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Já existe uma carteira com esse nome.')
})

test('a goal amount that is not a number never reaches the API', async () => {
  const api = open([])
  await userEvent.type(await screen.findByLabelText('Nome'), 'Casa')
  await userEvent.type(screen.getByLabelText('Meta (R$)'), 'abc')
  await userEvent.click(screen.getByRole('button', { name: 'Criar carteira' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('não é um número válido')
  expect(await api.sent('POST /wallets')).toHaveLength(0)
})

test('deleting asks first and says where the operations go', async () => {
  const api = open()
  await userEvent.click(await screen.findByRole('button', { name: 'Apagar Aposentadoria' }))
  const confirm = screen.getByRole('dialog', { name: 'Apagar carteira' })
  expect(confirm).toHaveTextContent('Tudo desta carteira (operações, renda fixa e proventos) vai para a Geral.')
  await userEvent.click(within(confirm).getByRole('button', { name: 'Apagar' }))
  await waitFor(() => expect(api.requests.some((r) => r.method === 'DELETE')).toBe(true))
})

test('declining the confirmation keeps the wallet', async () => {
  const api = open()
  await userEvent.click(await screen.findByRole('button', { name: 'Apagar Aposentadoria' }))
  await userEvent.click(within(screen.getByRole('dialog', { name: 'Apagar carteira' })).getByRole('button', { name: 'Cancelar' }))
  expect(api.requests.some((r) => r.method === 'DELETE')).toBe(false)
})

test('deleting the selected wallet goes back to Geral', async () => {
  open([wallet()], { wallet: 3 })
  expect(screen.getByLabelText('selecionada')).toHaveTextContent('3')
  await userEvent.click(await screen.findByRole('button', { name: 'Apagar Aposentadoria' }))
  await userEvent.click(within(screen.getByRole('dialog', { name: 'Apagar carteira' })).getByRole('button', { name: 'Apagar' }))
  await waitFor(() => expect(screen.getByLabelText('selecionada')).toHaveTextContent('null'))
})
