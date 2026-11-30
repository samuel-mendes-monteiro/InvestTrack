import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { renderWithApp } from '../test/render'
import { CONTACT_EMAIL, LegalPage } from './LegalPage'

test('says who to write to, who receives the data, where it is, and how to delete it', () => {
  renderWithApp(<LegalPage backTo="/" backLabel="Voltar ao início" />)

  for (const link of screen.getAllByRole('link', { name: CONTACT_EMAIL })) {
    expect(link).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
  }
  const privacy = screen.getByRole('region', { name: 'Política de privacidade' })
  for (const provider of ['Render', 'Neon', 'Resend']) {
    expect(privacy).toHaveTextContent(provider)
  }
  expect(privacy).toHaveTextContent('Estados Unidos')
  expect(privacy).toHaveTextContent('Perfil → Excluir conta')
  expect(privacy).toHaveTextContent('Perfil → Baixar meus dados')
  expect(screen.getByRole('region', { name: 'Termos de uso' })).toHaveTextContent('Não é recomendação de investimento')
  expect(screen.getByRole('link', { name: '← Voltar ao início' })).toHaveAttribute('href', '/')
})
