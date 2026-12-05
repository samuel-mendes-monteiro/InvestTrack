import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderWithApp } from '../test/render'
import { LandingPage } from './LandingPage'

test('the hero names tax alongside the portfolio', () => {
  renderWithApp(<LandingPage />)
  expect(screen.getByRole('heading', { level: 1, name: /imposto num lugar só/ })).toBeInTheDocument()
  expect(screen.getAllByRole('link', { name: 'Criar conta grátis' })[0]).toHaveAttribute('href', '/criar-conta')
})

test('sells what the app does today', () => {
  renderWithApp(<LandingPage />)
  for (const name of ['IR mensal com DARF', 'Declaração anual', 'Carteiras por objetivo', 'Importação da B3', 'Rentabilidade']) {
    expect(screen.getByRole('heading', { name })).toBeInTheDocument()
  }
  expect(screen.getByRole('heading', { name: 'Segurança' })).toBeInTheDocument()
})

test('shows no price and never promises day trade', () => {
  renderWithApp(<LandingPage />)
  expect(screen.queryByText(/\/ano|por ano|por mês|\bplano\b|R\$\s?99/i)).not.toBeInTheDocument()
  expect(screen.queryByText(/day trade/i)).not.toBeInTheDocument()
})

test('does not talk about open source or how passwords are stored', () => {
  renderWithApp(<LandingPage />)
  expect(screen.queryByText(/código aberto|licença MIT|Argon2/i)).not.toBeInTheDocument()
})
