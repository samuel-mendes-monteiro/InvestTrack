import { useWalletNames } from '../api/queries'

/** Name of a bucket: a wallet's, or "Geral" for null. */
export function useWalletName(): (id: number | null) => string {
  const wallets = useWalletNames()
  return (id) => (id === null ? 'Geral' : (wallets.data?.find((w) => w.id === id)?.name ?? '…'))
}
