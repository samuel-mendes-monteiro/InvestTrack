import { useSelectedWallet } from './selection'
import { useWalletName } from './useWalletName'

/** On a create form: where the new row will go, which is the wallet picked in the top bar. */
export function WalletLine() {
  const name = useWalletName()
  return <p className="muted wallet-line">Carteira: {name(useSelectedWallet())}</p>
}
