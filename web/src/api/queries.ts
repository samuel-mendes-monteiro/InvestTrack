import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSelectedWallet } from '../wallets/selection'
import { api, call } from './client'
import { rememberWallets } from './errors'
import type { components } from './schema'

export type Schemas = components['schemas']
export type Operation = Schemas['OperationOut']
export type OperationInput = Schemas['OperationCreate']

// Query keys name what the server owns. Pages share them: the portfolio
// fetched by one screen is reused from the cache by the next.
export const keys = {
  me: ['me'],
  portfolio: ['portfolio'],
  operations: ['operations'],
  wallets: ['wallets'],
} as const

// Every scoped query carries the selected wallet in its key (null = Geral), so
// switching never shows one wallet's numbers under another's name, and going
// back finds the cache of the one you left. `wallet` is sent only when picked:
// absent means everything.
const scope = (wallet: number | null) => (wallet === null ? {} : { wallet })

export type Wallet = Schemas['WalletOut']
export type WalletInput = Schemas['WalletIn']

/**
 * The wallets with their goal's progress. Valuing them replays each one's
 * history, so only the screens that show the progress ask for it.
 */
export function useWallets() {
  return useQuery({
    queryKey: keys.wallets,
    queryFn: () => call(api.GET('/api/wallets')),
    // A value is unknown (null) while a quote or the CDI loads: ask again
    // until every wallet has one, like the portfolio does while syncing.
    refetchInterval: (query) => (query.state.data?.some((w) => w.current == null) ? 5000 : false),
  })
}

/** Just the wallets' names and goals, nothing valued: the picker, the forms and "Mover para…". */
export function useWalletNames() {
  return useQuery({
    queryKey: [...keys.wallets, 'names'],
    queryFn: async () => {
      const wallets = await call(api.GET('/api/wallets', { params: { query: { progress: false } } }))
      rememberWallets(wallets)
      return wallets
    },
  })
}

/** The logged-in account: e-mail and since when. */
export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => call(api.GET('/api/auth/me')) })
}

export function usePortfolio() {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: [...keys.portfolio, wallet],
    queryFn: () => call(api.GET('/api/portfolio', { params: { query: scope(wallet) } })),
    // While the API downloads the CDI history, fixed income may be unknown or
    // a day behind. Ask again until it's done, instead of keeping those numbers
    // until the page is reloaded.
    refetchInterval: (query) => (query.state.data?.syncing ? 5000 : false),
  })
}

type Scope = {
  /** Every wallet's rows, whatever is selected: for tax, which ignores wallets. */
  all?: boolean
}

export function useOperations({ all = false }: Scope = {}) {
  const selected = useSelectedWallet()
  const wallet = all ? null : selected
  return useQuery({
    // 'all' is its own cache: Geral's key holds the same rows, but this one
    // never follows the selection.
    queryKey: all ? [...keys.operations, 'all'] : [...keys.operations, wallet],
    queryFn: () => call(api.GET('/api/operations', { params: { query: scope(wallet) } })),
  })
}

/**
 * After any change to operations, refetch everything. One trade moves
 * positions, totals, computed income (shares held on the record date), stock
 * events and the TWR, and the API is the one that knows how: guessing which
 * caches to patch here would copy its rules into the frontend.
 */
function useInvalidateAll() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries()
}

export function useCreateOperation() {
  const invalidate = useInvalidateAll()
  const wallet = useSelectedWallet()
  return useMutation({
    mutationFn: (body: OperationInput) => call(api.POST('/api/operations', { body: { ...body, wallet_id: wallet } })),
    onSuccess: invalidate,
  })
}

export function useUpdateOperation() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: OperationInput }) =>
      call(api.PUT('/api/operations/{operation_id}', { params: { path: { operation_id: id } }, body })),
    onSuccess: invalidate,
  })
}

export function useDeleteOperation() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) =>
      call(api.DELETE('/api/operations/{operation_id}', { params: { path: { operation_id: id } } })),
    onSuccess: invalidate,
  })
}

export type Income = Schemas['IncomeOut']
export type IncomeInput = Schemas['IncomeCreate']

export function useIncomes() {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: ['income', wallet],
    queryFn: () => call(api.GET('/api/income', { params: { query: scope(wallet) } })),
  })
}

export function useMonthlyIncome(year: number | null) {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: ['income', 'monthly', wallet, year],
    queryFn: () => call(api.GET('/api/income/monthly', { params: { query: { year: year!, ...scope(wallet) } } })),
    enabled: year != null, // waits until there is a year to ask for
  })
}

export function useCreateIncome() {
  const invalidate = useInvalidateAll()
  const wallet = useSelectedWallet()
  return useMutation({
    mutationFn: (body: IncomeInput) => call(api.POST('/api/income', { body: { ...body, wallet_id: wallet } })),
    onSuccess: invalidate,
  })
}

export function useDeleteIncome() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) => call(api.DELETE('/api/income/{income_id}', { params: { path: { income_id: id } } })),
    onSuccess: invalidate,
  })
}

export type StockEvent = Schemas['StockEventOut']

export function useStockEvents() {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: ['stock-events', wallet],
    queryFn: () => call(api.GET('/api/stock-events', { params: { query: scope(wallet) } })),
  })
}

const bonusPath = (e: StockEvent) => ({ params: { path: { ticker: e.ticker, record_date: e.record_date } } })

export function useSetBonusCost() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ event, unitCost }: { event: StockEvent; unitCost: string }) =>
      call(api.PUT('/api/stock-events/{ticker}/{record_date}/unit-cost', { ...bonusPath(event), body: { unit_cost: unitCost } })),
    onSuccess: invalidate,
  })
}

export function useDeleteBonusCost() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (event: StockEvent) => call(api.DELETE('/api/stock-events/{ticker}/{record_date}/unit-cost', bonusPath(event))),
    onSuccess: invalidate,
  })
}

export type FixedIncome = Schemas['FixedIncomeOut']
export type FixedIncomeInput = Schemas['FixedIncomeCreate']

const TICKER = /^[A-Z0-9]{4,12}$/

/**
 * Price of `ticker` on `day`, to suggest in a new operation: the current
 * quote for today, B3's close for an earlier day. Asks only for something
 * shaped like a ticker; a 404 (no price known) is an answer, not an error to retry.
 */
export function usePriceOn(ticker: string, day: string) {
  return useQuery({
    queryKey: ['price', ticker, day],
    queryFn: () =>
      call(api.GET('/api/prices/{ticker}', { params: { path: { ticker }, query: { date: day } } })),
    // B3's history starts in 1986: an earlier year is a date still being typed.
    enabled: TICKER.test(ticker) && day >= '1986-01-01',
    retry: false,
    staleTime: 5 * 60_000,
  })
}

/**
 * Every ticker B3 traded on its latest day, for the ticker field's
 * suggestions. Asked once a day: ~1,400 short names, filtered as the user types.
 */
export function useTickers() {
  return useQuery({
    queryKey: ['tickers'],
    queryFn: () => call(api.GET('/api/tickers')),
    staleTime: 24 * 60 * 60_000,
    gcTime: 24 * 60 * 60_000,
  })
}

export function useFixedIncome({ all = false }: Scope = {}) {
  const selected = useSelectedWallet()
  const wallet = all ? null : selected
  return useQuery({
    queryKey: all ? ['fixed-income', 'all'] : ['fixed-income', wallet],
    queryFn: () => call(api.GET('/api/fixed-income', { params: { query: scope(wallet) } })),
    // The API syncs the CDI in the background; until it lands, values are
    // unknown (as_of null). Ask again every few seconds instead of telling the
    // user to reload, and stop as soon as everything has a value.
    refetchInterval: (query) => (query.state.data?.some((f) => f.as_of == null) ? 3000 : false),
  })
}

const investment = (id: number) => ({ params: { path: { investment_id: id } } })

export function useCreateFixedIncome() {
  const invalidate = useInvalidateAll()
  const wallet = useSelectedWallet()
  return useMutation({
    mutationFn: (body: FixedIncomeInput) => call(api.POST('/api/fixed-income', { body: { ...body, wallet_id: wallet } })),
    onSuccess: invalidate,
  })
}

export type TreasuryInput = Omit<Schemas['TreasuryCreate'], 'wallet_id'>

/** Titles on sale on `day`, with their price and rate, for the purchase form. */
export function useTreasuryTitles(day: string) {
  return useQuery({
    queryKey: ['treasury-titles', day],
    queryFn: () => call(api.GET('/api/treasury/titles', { params: { query: { day } } })),
    enabled: /^\d{4}-\d{2}-\d{2}$/.test(day),
    // The first time, the API downloads the Tesouro's file in the background:
    // ask again until the titles arrive.
    refetchInterval: (query) => (query.state.data?.length === 0 ? 5000 : false),
  })
}

export type TreasuryPurchase = Schemas['TreasuryOut']

export function useTreasury() {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: ['treasury', wallet],
    queryFn: () => call(api.GET('/api/treasury', { params: { query: scope(wallet) } })),
    // The prices download in the background the first time: ask again until they land.
    refetchInterval: (query) => (query.state.data?.some((t) => t.as_of == null) ? 5000 : false),
  })
}

/** One title's buy-back price since `since`, and its change in a day, 30 days and a year. */
export function useTreasuryHistory(title: { kind: Schemas['TitleKind']; maturity: string } | null, since: string) {
  return useQuery({
    queryKey: ['treasury-history', title?.kind, title?.maturity, since],
    queryFn: () =>
      call(api.GET('/api/treasury/history', { params: { query: { kind: title!.kind, maturity: title!.maturity, since } } })),
    enabled: title != null,
    placeholderData: (previous) => previous, // keep the old curve while a new period loads
  })
}

export function useUpdateTreasury() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: TreasuryInput }) =>
      call(api.PUT('/api/treasury/{investment_id}', { ...investment(id), body })),
    onSuccess: invalidate,
  })
}

export type TreasurySaleInput = Schemas['TreasurySaleIn']

/** Sell units of a purchase back to the Tesouro (an early redemption). */
export function useSellTreasury() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: TreasurySaleInput }) =>
      call(api.POST('/api/treasury/{investment_id}/sales', { ...investment(id), body })),
    onSuccess: invalidate,
  })
}

export function useDeleteTreasurySale() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, saleId }: { id: number; saleId: number }) =>
      call(
        api.DELETE('/api/treasury/{investment_id}/sales/{sale_id}', {
          params: { path: { investment_id: id, sale_id: saleId } },
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useDeleteTreasury() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) =>
      call(api.DELETE('/api/treasury/{investment_id}', investment(id))),
    onSuccess: invalidate,
  })
}

export function useCreateTreasury() {
  const invalidate = useInvalidateAll()
  const wallet = useSelectedWallet()
  return useMutation({
    mutationFn: (body: TreasuryInput) => call(api.POST('/api/treasury', { body: { ...body, wallet_id: wallet } })),
    onSuccess: invalidate,
  })
}

export function useUpdateFixedIncome() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: FixedIncomeInput }) =>
      call(api.PUT('/api/fixed-income/{investment_id}', { params: { path: { investment_id: id } }, body })),
    onSuccess: invalidate,
  })
}

/** Redeem everything on a day, or undo the redemption with null. */
export function useRedeem() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, day }: { id: number; day: string | null }) =>
      call(api.PUT('/api/fixed-income/{investment_id}/redemption', { ...investment(id), body: { redeemed_on: day } })),
    onSuccess: invalidate,
  })
}

export function useDeleteFixedIncome() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) => call(api.DELETE('/api/fixed-income/{investment_id}', investment(id))),
    onSuccess: invalidate,
  })
}

export function useAddPartialRedemption() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, date, gross }: { id: number; date: string; gross: string }) =>
      call(api.POST('/api/fixed-income/{investment_id}/partial-redemptions', { ...investment(id), body: { date, gross } })),
    onSuccess: invalidate,
  })
}

export function useDeletePartialRedemption() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, redemptionId }: { id: number; redemptionId: number }) =>
      call(
        api.DELETE('/api/fixed-income/{investment_id}/partial-redemptions/{redemption_id}', {
          params: { path: { investment_id: id, redemption_id: redemptionId } },
        }),
      ),
    onSuccess: invalidate,
  })
}

export type ImportResult = Schemas['ImportOut']

const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

/**
 * The import endpoints take the .xlsx bytes as the whole request body, not a
 * multipart form. The schema types that body as a string (OpenAPI's
 * "binary"); the File goes through untouched, with the spreadsheet's type.
 */
function sendStatement(path: '/api/imports/b3/preview' | '/api/imports/b3', file: File, wallet: number | null) {
  return call(
    api.POST(path, {
      params: { query: scope(wallet) },
      body: file as unknown as string,
      bodySerializer: (body) => body as unknown as BodyInit,
      headers: { 'Content-Type': XLSX },
    }),
  )
}

/** What importing would add. A mutation, not a query: the file is the input, and nothing is cached. */
export function usePreviewImport() {
  const wallet = useSelectedWallet()
  return useMutation({ mutationFn: (file: File) => sendStatement('/api/imports/b3/preview', file, wallet) })
}

export function useImport() {
  const invalidate = useInvalidateAll()
  const wallet = useSelectedWallet()
  return useMutation({ mutationFn: (file: File) => sendStatement('/api/imports/b3', file, wallet), onSuccess: invalidate })
}

export type Period = Schemas['Period']

export function usePerformance(period: Period) {
  const wallet = useSelectedWallet()
  return useQuery({
    queryKey: ['performance', wallet, period],
    queryFn: () => call(api.GET('/api/performance', { params: { query: { period, ...scope(wallet) } } })),
    // While another period loads, keep showing the current one instead of
    // flashing the loading text: the buttons stay put under the user's mouse.
    placeholderData: keepPreviousData,
    // The first time, the API downloads years of B3, Ibovespa and CDI history
    // in the background (~1 min). Poll while it says so, then stop.
    refetchInterval: (query) => (query.state.data?.syncing ? 5000 : false),
  })
}

export type TaxMonth = Schemas['TaxMonthOut']
export type TaxMonthDetail = Schemas['TaxMonthDetailOut']
export type TaxClass = Schemas['TaxClass']

// Everything under ['tax'] comes from one calculation over the whole history,
// so any change (a DARF, a correction, the opening losses) refetches all of it.
function useInvalidateTax() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: ['tax'] })
}

export function useTaxYear(year: number) {
  return useQuery({
    queryKey: ['tax', 'year', year],
    queryFn: () => call(api.GET('/api/tax/{year}', { params: { path: { year } } })),
    placeholderData: keepPreviousData, // keep the table while another year loads
  })
}

export function useTaxMonth(year: number, month: number) {
  return useQuery({
    queryKey: ['tax', 'month', year, month],
    queryFn: () => call(api.GET('/api/tax/{year}/{month}', { params: { path: { year, month } } })),
  })
}

export function useTaxSettings() {
  return useQuery({ queryKey: ['tax', 'settings'], queryFn: () => call(api.GET('/api/tax/settings')) })
}

export function useSetTaxSettings() {
  const invalidate = useInvalidateTax()
  return useMutation({
    mutationFn: (body: Schemas['TaxSettingsIO']) => call(api.PUT('/api/tax/settings', { body })),
    onSuccess: invalidate,
  })
}

export function useMarkDarfPaid() {
  const invalidate = useInvalidateTax()
  return useMutation({
    mutationFn: ({ year, month, paidOn }: { year: number; month: number; paidOn: string }) =>
      call(api.PUT('/api/tax/darf/{year}/{month}', { params: { path: { year, month } }, body: { paid_on: paidOn } })),
    onSuccess: invalidate,
  })
}

export function useUnmarkDarfPaid() {
  const invalidate = useInvalidateTax()
  return useMutation({
    mutationFn: ({ year, month }: { year: number; month: number }) =>
      call(api.DELETE('/api/tax/darf/{year}/{month}', { params: { path: { year, month } } })),
    onSuccess: invalidate,
  })
}

export function useSetTaxClass() {
  const invalidate = useInvalidateTax()
  return useMutation({
    mutationFn: ({ ticker, taxClass }: { ticker: string; taxClass: TaxClass }) =>
      call(api.PUT('/api/tax/classes/{ticker}', { params: { path: { ticker } }, body: { tax_class: taxClass } })),
    onSuccess: invalidate,
  })
}

export type Declaration = Schemas['DeclarationOut']

/** The annual IRPF declaration of `year`: every section from one calculation. */
export function useDeclaration(year: number) {
  return useQuery({
    queryKey: ['tax', 'declaration', year],
    queryFn: () => call(api.GET('/api/tax/{year}/declaration', { params: { path: { year } } })),
    // No placeholder (unlike the monthly table): another year's values, still on
    // screen with their copy buttons while this one loads, could be copied by mistake.
  })
}

// A CNPJ shows up in every year's declaration (and the bank's on the
// investment): refetch those, and nothing else.
function useInvalidateCnpj() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['tax', 'declaration'] }),
      queryClient.invalidateQueries({ queryKey: ['fixed-income'] }),
    ])
}

/** The user's CNPJ for a ticker, over B3's. Typed masked or plain; the API checks it. */
export function useSetCnpj() {
  const invalidate = useInvalidateCnpj()
  return useMutation({
    mutationFn: ({ ticker, cnpj }: { ticker: string; cnpj: string }) =>
      call(api.PUT('/api/tax/cnpj/{ticker}', { params: { path: { ticker } }, body: { cnpj } })),
    onSuccess: invalidate,
  })
}

/** Drop the user's correction: B3's CNPJ, if any, is back. */
export function useClearCnpj() {
  const invalidate = useInvalidateCnpj()
  return useMutation({
    mutationFn: (ticker: string) => call(api.DELETE('/api/tax/cnpj/{ticker}', { params: { path: { ticker } } })),
    onSuccess: invalidate,
  })
}

/** The issuing bank's CNPJ of a fixed-income investment; null clears it. */
export function useSetIssuerCnpj() {
  const invalidate = useInvalidateCnpj()
  return useMutation({
    mutationFn: ({ id, cnpj }: { id: number; cnpj: string | null }) =>
      call(api.PUT('/api/fixed-income/{investment_id}/cnpj', { ...investment(id), body: { cnpj } })),
    onSuccess: invalidate,
  })
}

// Wallets: their numbers (current, progress) come from the whole history, so
// any wallet change refetches everything, like an operation does.

export function useCreateWallet() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (body: WalletInput) => call(api.POST('/api/wallets', { body })),
    onSuccess: invalidate,
  })
}

export function useUpdateWallet() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: WalletInput }) =>
      call(api.PUT('/api/wallets/{wallet_id}', { params: { path: { wallet_id: id } }, body })),
    onSuccess: invalidate,
  })
}

/** Deleting a wallet moves everything in it to Geral. */
export function useDeleteWallet() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) => call(api.DELETE('/api/wallets/{wallet_id}', { params: { path: { wallet_id: id } } })),
    onSuccess: invalidate,
  })
}

type Target = number | null // a wallet id, or null for Geral

export function useMoveOperations() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ ids, walletId }: { ids: number[]; walletId: Target }) =>
      call(api.POST('/api/operations/move', { body: { ids, wallet_id: walletId } })),
    onSuccess: invalidate,
  })
}

export function useMoveIncome() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, walletId }: { id: number; walletId: Target }) =>
      call(api.PUT('/api/income/{income_id}/wallet', { params: { path: { income_id: id } }, body: { wallet_id: walletId } })),
    onSuccess: invalidate,
  })
}

export function useMoveTreasury() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, walletId }: { id: number; walletId: Target }) =>
      call(api.PUT('/api/treasury/{investment_id}/wallet', { ...investment(id), body: { wallet_id: walletId } })),
    onSuccess: invalidate,
  })
}

export function useMoveFixedIncome() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, walletId }: { id: number; walletId: Target }) =>
      call(api.PUT('/api/fixed-income/{investment_id}/wallet', { ...investment(id), body: { wallet_id: walletId } })),
    onSuccess: invalidate,
  })
}
