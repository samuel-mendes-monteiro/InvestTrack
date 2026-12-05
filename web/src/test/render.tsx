import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { ConfirmProvider } from '../components/Confirm'
import { selectWallet } from '../wallets/selection'

/**
 * Render with a fresh cache (no retries, so errors show at once) and a router.
 * Every render starts in Geral unless `wallet` preselects one.
 */
export function renderWithApp(ui: ReactNode, { path = '/', wallet = null }: { path?: string; wallet?: number | null } = {}) {
  selectWallet(wallet)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <ConfirmProvider>{ui}</ConfirmProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { ...result, client }
}
