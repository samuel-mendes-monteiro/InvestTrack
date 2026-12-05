import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import '@fontsource-variable/inter'
// Stylesheets in cascade order: tokens first, then shared rules, then one file per area.
import './styles/tokens.css'
import './styles/base.css'
import './styles/shell.css'
import './styles/carteira.css'
import './styles/landing.css'
import './styles/profile.css'
import './styles/help.css'
import './styles/operations.css'
import './styles/dialogs.css'
import './styles/tax.css'
import './styles/income.css'
import './styles/wallets.css'
import './styles/auth.css'
import App from './App.tsx'
import { ConfirmProvider } from './components/Confirm'

// Before v1.0 the session token was kept in localStorage; it is now an
// HttpOnly cookie, so drop the old copy instead of leaving it lying around.
try {
  localStorage.removeItem('investtrack.token')
} catch {
  // storage blocked: nothing was saved there either
}

// One cache for everything the server owns (portfolio, income, ...). Screens
// read through it instead of keeping their own copies in React state.
const queryClient = new QueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ConfirmProvider>
          <App />
        </ConfirmProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
