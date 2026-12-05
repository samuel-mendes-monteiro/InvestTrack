import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { Modal } from './Modal'

test('the header has a close button, and the first field still gets the focus', async () => {
  let closed = 0
  render(
    <Modal title="Carteiras" onClose={() => closed++}>
      <label>
        Nome
        <input />
      </label>
    </Modal>,
  )
  expect(screen.getByLabelText('Nome')).toHaveFocus()
  await userEvent.click(screen.getByRole('button', { name: 'Fechar janela' }))
  expect(closed).toBe(1)
})
