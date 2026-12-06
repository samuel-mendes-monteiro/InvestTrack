import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test } from 'vitest'
import { resetSession } from '../api/session'
import App from '../App'
import { fakeApi } from '../test/fakeApi'
import { renderWithApp } from '../test/render'
import { wallet } from '../test/samples'

const ME = { status: 200, body: { id: 1, email: 'ana@example.com', created_at: '2026-03-15T12:00:00Z' } }
const WALLETS = { body: [wallet({ id: 3, name: 'Aposentadoria' })] }

beforeEach(() => resetSession())

test('the header names the page', async () => {
  fakeApi({ 'GET /auth/me': ME })
  renderWithApp(<App />, { path: '/rentabilidade' })
  expect(await screen.findByRole('heading', { level: 1, name: 'Rentabilidade' })).toBeInTheDocument()
})

test('the header shows the selected wallet on wallet pages', async () => {
  fakeApi({ 'GET /auth/me': ME, 'GET /wallets': WALLETS })
  renderWithApp(<App />, { path: '/', wallet: 3 })
  const title = await screen.findByRole('heading', { level: 1, name: 'Carteira' })
  expect(await screen.findByText('· Aposentadoria')).toBeInTheDocument()
  expect(title.parentElement).toContainElement(screen.getByText('· Aposentadoria'))
})

test('Imposto ignores the wallet', async () => {
  fakeApi({ 'GET /auth/me': ME, 'GET /wallets': WALLETS })
  renderWithApp(<App />, { path: '/imposto', wallet: 3 })
  expect(await screen.findByRole('heading', { level: 1, name: 'Imposto' })).toBeInTheDocument()
  await screen.findByRole('button', { name: 'Carteira: Aposentadoria' }) // the names have loaded
  expect(screen.queryByText('· Aposentadoria')).not.toBeInTheDocument()
})

test('Perfil keeps its own title', async () => {
  fakeApi({ 'GET /auth/me': ME })
  renderWithApp(<App />, { path: '/perfil' })
  expect(await screen.findByRole('heading', { level: 1, name: 'Perfil' })).toBeInTheDocument()
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
})

test('one picker and one account button', async () => {
  fakeApi({ 'GET /auth/me': ME })
  renderWithApp(<App />)
  expect(await screen.findAllByRole('button', { name: /^Carteira:/ })).toHaveLength(1)
  expect(await screen.findAllByRole('button', { name: 'Conta de ana@example.com' })).toHaveLength(1)
  expect(screen.getByRole('navigation', { name: 'Áreas' })).toBeInTheDocument()
})

test('the menu button opens the areas drawer; Escape and picking an area close it', async () => {
  const user = userEvent.setup()
  fakeApi({ 'GET /auth/me': ME })
  renderWithApp(<App />)
  const toggle = await screen.findByRole('button', { name: 'Abrir menu' })
  const nav = screen.getByRole('navigation', { name: 'Áreas' })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')

  await user.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  expect(nav).toHaveClass('open')
  expect(screen.getByRole('button', { name: 'Fechar menu' })).toHaveFocus()

  await user.keyboard('{Escape}')
  expect(nav).not.toHaveClass('open')
  expect(toggle).toHaveFocus()

  await user.click(toggle)
  await user.click(screen.getByRole('link', { name: 'Proventos' }))
  expect(nav).not.toHaveClass('open')
  expect(await screen.findByRole('heading', { level: 1, name: 'Proventos' })).toBeInTheDocument()
})
