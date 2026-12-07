import type { Schemas } from '../api/queries'
import { brDate, isZero } from '../format'

export const MONTH_ABBR = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
export const MONTH_NAMES = [
  'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
]

export const TAX_CLASSES: Record<Schemas['TaxClass'], string> = {
  STOCK: 'Ação',
  UNIT: 'Unit',
  ETF: 'ETF',
  BDR: 'BDR',
  FII: 'FII',
  FIXED_INCOME_ETF: 'ETF de renda fixa',
}

/** Monthly stock sales up to this are exempt from income tax. */
export const EXEMPTION_LIMIT = '20000'

/** Under every tax view, monthly and annual. */
// Shown at the top of the tax page, over both tabs: the user checks the
// numbers before paying a DARF or filing, not after.
export const TAX_DISCLAIMER =
  'Confira os dados antes de pagar um DARF ou declarar: os números são informativos e não substituem os informes da corretora, da B3 nem um contador.'

// The monthly page's warnings, as they read in the annual declaration too.
export const FEES_NOTE =
  'Operações importadas da B3 vêm sem taxas, por isso o lucro pode estar um pouco acima do real. Edite as taxas da operação para o valor exato.'
export const SAME_DAY_NOTE =
  'Este mês tem compra e venda do mesmo ativo no mesmo dia. Se foi day trade, o InvestTrack não calcula esse imposto.'
export const EXCLUDED_NOTE = 'ETFs de renda fixa ficam fora: o imposto é retido na fonte.'

/** "Jan, Fev" from the API's first days of months ("2026-01-01"). */
export function monthList(months: string[]): string {
  return months.map((m) => MONTH_ABBR[Number(m.slice(5, 7)) - 1]).join(', ')
}

// --- Declaração anual ---------------------------------------------------------

/** Bens e Direitos: "03-01" -> what the program calls it. */
export const ASSET_CODES: Record<string, string> = {
  '03-01': 'Ações',
  '07-03': 'Fundos Imobiliários (FII)',
  '07-09': 'Fundos de Índice (ETF)',
  '07-08': 'Fundos de Índice de Renda Fixa',
  '04-04': 'Ativos negociados em bolsa (BDR)',
  '04-02': 'Títulos sujeitos à tributação (CDB)',
  '04-03': 'Títulos isentos (LCI/LCA)',
}

/** Lines of the income sheets, by their number in the program. */
export const INCOME_LINES: Record<string, string> = {
  '09': 'Lucros e dividendos recebidos',
  '26': 'Outros: rendimentos de FII',
  '12': 'Rendimentos de LCI/LCA',
  '18': 'Bonificações em ações',
  '20': 'Ganhos líquidos em ações até R$ 20.000 no mês',
  '10': 'Juros sobre capital próprio',
  '06': 'Rendimentos de aplicações financeiras',
}

const SHARE_NOUNS: Record<Schemas['TaxClass'], string> = {
  STOCK: 'ações',
  UNIT: 'units',
  FII: 'cotas',
  ETF: 'cotas',
  FIXED_INCOME_ETF: 'cotas',
  BDR: 'BDRs',
}

type Formatters = { brl: (v: string) => string; quantity: (v: string) => string }

/**
 * The Discriminação of a Bens e Direitos item, ready to paste:
 * "200 ações PETR4 — PETROBRAS. Custo médio R$ 30,25." A position sold out
 * during the year says so, with the quantity it had on the previous 31/12.
 */
export function discriminacao(item: Schemas['AssetItemOut'], year: number, { brl, quantity }: Formatters): string {
  const soldOut = isZero(item.quantity)
  const shares = `${quantity(soldOut ? item.quantity_before : item.quantity)} ${SHARE_NOUNS[item.tax_class]} ${item.ticker}`
  const who = item.name ? ` — ${item.name}` : ''
  return soldOut ? `${shares}${who}. Posição vendida em ${year}.` : `${shares}${who}. Custo médio ${brl(item.avg_price)}.`
}

// The spec leaves the broker out of the discriminação: InvestTrack doesn't know it.
export const BROKER_NOTE = 'Acrescente na discriminação o nome da corretora onde os ativos estão custodiados.'

export const SPLIT_NOTE = 'IR fonte e imposto pago divididos entre Comum e FII na proporção das vendas e do imposto de cada grupo.'

export const codesBanner = (codesYear: number) =>
  `Códigos da declaração de ${codesYear}; confira quando a Receita publicar o programa de ${codesYear + 1}.`

export const previewBanner = (end: string) => `Prévia: valores até hoje (${brDate(end)}).`

type Warning = Schemas['DeclarationWarningOut']

const MONTHLY_NOTES: Record<NonNullable<Warning['monthly_warning']>, string> = {
  SAME_DAY_TRADES: SAME_DAY_NOTE,
  SALES_WITHOUT_FEES: FEES_NOTE,
  PAID_AMOUNT_DIFFERS: 'O valor marcado como pago é diferente do DARF recalculado. Confira na aba Mensal.',
  EXCLUDED_ASSETS: EXCLUDED_NOTE,
}

/**
 * A declaration warning in words. `fixedNames` names the fixed-income
 * investments; BEFORE_START's link to the opening dialog and
 * BONUS_COST_MISSING's to the operations page are the caller's.
 */
export function declarationWarning(w: Warning, fixedNames: Record<number, string>, startMonth: string | null): string {
  const tickers = w.tickers.join(', ')
  switch (w.code) {
    case 'MISSING_CNPJ': {
      const fixed = w.fixed_income_ids.map((id) => fixedNames[id] ?? 'aplicação de renda fixa')
      return `Sem CNPJ: ${[...w.tickers, ...fixed].join(', ')}. Informe nas linhas com "CNPJ não encontrado".`
    }
    case 'INCOME_MAYBE_MISSING':
      return `${tickers}: o histórico de proventos da B3 pode não alcançar todo o período em que você teve o ativo neste ano. Confira no informe de rendimentos da corretora.`
    case 'LARGE_DIVIDENDS':
      return `${tickers}: mais de R$ 50.000 em dividendos de uma mesma empresa em ${monthList(w.months)}. A Lei 15.270/2025 prevê imposto retido acima desse valor, que o InvestTrack não calcula.`
    case 'INCOME_TO_REVIEW':
      return `${tickers}: proventos de BDR ou ETF não entram nas fichas acima. Revise como declará-los.`
    case 'BONUS_COST_MISSING':
      return `Bonificação sem custo informado: ${tickers}. O custo dessas ações entra como zero na ficha de Bens e Direitos e a linha 18 fica de fora. Informe o custo na página de Operações.`
    case 'BEFORE_START':
      if (startMonth == null) return 'Os meses antes da primeira venda não foram calculados.'
      return `Os meses antes de ${MONTH_NAMES[Number(startMonth.slice(5, 7)) - 1]} de ${startMonth.slice(0, 4)} (início do cálculo) não foram calculados.`
    case 'MONTHLY':
      return `${monthList(w.months)}: ${w.monthly_warning ? MONTHLY_NOTES[w.monthly_warning] : ''}`
  }
}

/** "2026-02-27" -> "27/02". */
export function dayMonth(iso: string): string {
  const [, month, day] = iso.slice(0, 10).split('-')
  return `${day}/${month}`
}
