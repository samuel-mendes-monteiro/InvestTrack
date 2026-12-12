import { lazy, type ReactNode } from 'react'
import { BarsIcon, ChartIcon, CoinsIcon, LandmarkIcon, ListIcon, ReceiptIcon, WalletIcon } from '../components/Icons'

// Each page is its own chunk, downloaded the first time it's opened: the login
// screen doesn't wait for the charting library, and a page's code only loads
// for people who visit it.
const PortfolioPage = lazy(() => import('../portfolio/PortfolioPage').then((m) => ({ default: m.PortfolioPage })))
const NetWorthPage = lazy(() => import('../networth/NetWorthPage').then((m) => ({ default: m.NetWorthPage })))
const PerformancePage = lazy(() => import('../performance/PerformancePage').then((m) => ({ default: m.PerformancePage })))
const OperationsPage = lazy(() => import('../operations/OperationsPage').then((m) => ({ default: m.OperationsPage })))
const IncomePage = lazy(() => import('../income/IncomePage').then((m) => ({ default: m.IncomePage })))
const TreasuryPage = lazy(() => import('../treasury/TreasuryPage').then((m) => ({ default: m.TreasuryPage })))
const TaxPage = lazy(() => import('../tax/TaxPage').then((m) => ({ default: m.TaxPage })))

export type Page = {
  path: string
  label: string
  icon: ReactNode
  element: ReactNode
  /** Whether the page shows the selected wallet's data (Imposto is always the whole account). */
  walletScoped: boolean
}

// Each area has its own URL, so reload, back/forward and bookmarks work.
export const PAGES: Page[] = [
  { path: '/', label: 'Carteira', icon: <WalletIcon />, element: <PortfolioPage />, walletScoped: true },
  { path: '/patrimonio', label: 'Patrimônio', icon: <BarsIcon />, element: <NetWorthPage />, walletScoped: true },
  { path: '/rentabilidade', label: 'Rentabilidade', icon: <ChartIcon />, element: <PerformancePage />, walletScoped: true },
  { path: '/tesouro', label: 'Tesouro', icon: <LandmarkIcon />, element: <TreasuryPage />, walletScoped: true },
  { path: '/proventos', label: 'Proventos', icon: <CoinsIcon />, element: <IncomePage />, walletScoped: true },
  { path: '/imposto', label: 'Imposto', icon: <ReceiptIcon />, element: <TaxPage />, walletScoped: false },
  { path: '/operacoes', label: 'Operações', icon: <ListIcon />, element: <OperationsPage />, walletScoped: true },
]
