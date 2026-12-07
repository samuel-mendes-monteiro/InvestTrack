import { useDeleteFixedIncome, type FixedIncome } from '../api/queries'
import { useConfirm } from '../components/useConfirm'

/**
 * Delete an investment from its row, after asking: the same "Apagar" a
 * trade has, in Operações and in the Carteira's fixed income card.
 */
export function useDeleteInvestment() {
  const remove = useDeleteFixedIncome()
  const confirm = useConfirm()

  async function ask(investment: FixedIncome) {
    const message = `${investment.name}, com os resgates dela. Isso não pode ser desfeito.`
    if (await confirm({ title: 'Apagar aplicação?', message })) remove.mutate(investment.id)
  }

  return { ask, remove }
}
