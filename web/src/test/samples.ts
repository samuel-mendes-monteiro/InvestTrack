import type { Schemas } from '../api/queries'

// API responses shaped exactly like the real ones (decimals as strings).

export function position(overrides: Partial<Schemas['PositionOut']> = {}): Schemas['PositionOut'] {
  return {
    ticker: 'PETR4',
    quantity: '100.00000000',
    avg_price: '30.00',
    realized_profit: '0.00',
    current_price: '33.00',
    price_as_of: '2026-11-14T13:44:43Z',
    price_stale: false,
    invested: '3000.00',
    current_value: '3300.00',
    result: '300.00',
    result_pct: '10.00',
    income: '45.10',
    ...overrides,
  }
}

export function portfolio(
  positions: Schemas['PositionOut'][],
  totals: Partial<Schemas['PortfolioTotals']> = {},
): Schemas['PortfolioOut'] {
  return {
    positions,
    totals: {
      invested: '3000.00',
      current_value: '3300.00',
      result: '300.00',
      result_pct: '10.00',
      realized_profit: '0.00',
      income: '45.10',
      income_pending: '0.00',
      fixed_income: '0.00',
      treasury: '0.00',
      ...totals,
    },
    syncing: false,
  }
}

export function operation(overrides: Partial<Schemas['OperationOut']> = {}): Schemas['OperationOut'] {
  return {
    id: 1,
    ticker: 'PETR4',
    op_type: 'BUY',
    date: '2026-03-10',
    quantity: '100.00000000',
    price: '30.00',
    fees: '4.90',
    wallet_id: null,
    ...overrides,
  }
}

export function income(overrides: Partial<Schemas['IncomeOut']> = {}): Schemas['IncomeOut'] {
  return {
    id: null,
    ticker: 'PETR4',
    income_type: 'DIVIDEND',
    date: '2026-03-20',
    record_date: '2026-03-05',
    quantity: '100.00000000',
    rate: '0.4512',
    amount: '45.12',
    tax: '0.00',
    net: '45.12',
    source: 'B3',
    pending: false,
    wallet_id: null,
    ...overrides,
  }
}

export function month(year: number, m: number, overrides: Partial<Schemas['MonthlyIncomeOut']> = {}) {
  return { year, month: m, dividend: '0.00', jcp: '0.00', distribution: '0.00', tax: '0.00', net: '0.00', ...overrides }
}

export function stockEvent(overrides: Partial<Schemas['StockEventOut']> = {}): Schemas['StockEventOut'] {
  return {
    ticker: 'ITSA4',
    event_type: 'BONUS',
    record_date: '2026-02-01',
    multiplier: '1.1',
    quantity_before: '100.00000000',
    quantity_after: '110.00000000',
    unit_cost: null,
    ...overrides,
  }
}

export function fixedIncome(overrides: Partial<Schemas['FixedIncomeOut']> = {}): Schemas['FixedIncomeOut'] {
  return {
    id: 1,
    name: 'CDB Banco X',
    product: 'CDB',
    indexer: 'CDI',
    rate: '110.00',
    start: '2026-01-05',
    maturity: '2027-01-05',
    amount: '5000.00',
    principal: '5000.00',
    gross: '5400.10',
    iof: '0.00',
    ir: '80.02',
    net: '5320.08',
    gross_return: '8.00',
    as_of: '2026-11-13',
    estimated: false,
    redeemed_on: null,
    status: 'ACTIVE',
    partial_redemptions: [],
    issuer_cnpj: null,
    wallet_id: null,
    ...overrides,
  }
}

export function performance(overrides: Partial<Schemas['PerformanceOut']> = {}): Schemas['PerformanceOut'] {
  return {
    start: '2026-01-05',
    as_of: '2026-11-13',
    twr: '48.8213',
    twr_price: '45.1000',
    cdi: '12.0811',
    ibovespa: '7.4172',
    pct_of_cdi: '404.11',
    pct_of_cdi_price: '373.31',
    syncing: false,
    invested_now: '6000.00',
    points: [
      { date: '2026-01-05', twr: '0', twr_price: '0', cdi: '0', ibovespa: '0', value: '3000.00', net_worth: '3000.00', invested: '3000.00' },
      { date: '2026-11-13', twr: '48.8213', twr_price: '45.1', cdi: '12.0811', ibovespa: null, value: '8405.95', net_worth: '8390.15', invested: '5000.00' },
    ],
    ...overrides,
  }
}

export function taxMonth(overrides: Partial<Schemas['TaxMonthOut']> = {}): Schemas['TaxMonthOut'] {
  return {
    month: '2026-02-01',
    stock_sales: '31000.00',
    comum_result: '2100.00',
    comum_tax: '315.00',
    fii_result: '0.00',
    fii_tax: '0.00',
    irrf: '0.15',
    darf: '314.85',
    carried_out: '0.00',
    due_date: '2026-03-31',
    status: 'DUE',
    paid_on: null,
    paid_amount: null,
    warnings: [],
    ...overrides,
  }
}

export function taxYear(months: Schemas['TaxMonthOut'][], overrides: Partial<Schemas['TaxYearOut']> = {}): Schemas['TaxYearOut'] {
  return { year: 2026, months, comum_loss_end: '0.00', fii_loss_end: '0.00', start_month: '2026-01-01', ...overrides }
}

export function taxDetail(overrides: Partial<Schemas['TaxMonthDetailOut']> = {}): Schemas['TaxMonthDetailOut'] {
  return {
    ...taxMonth(),
    sales: [
      {
        ticker: 'PETR4',
        tax_class: 'STOCK',
        date: '2026-02-10',
        quantity: '1000.00000000',
        sale_value: '31000.00',
        cost: '28900.00',
        fees: '0.00',
        result: '2100.00',
        group: 'COMUM',
      },
    ],
    comum: { result: '2100.00', loss_before: '0.00', loss_used: '0.00', loss_after: '0.00', tax: '315.00' },
    fii: { result: '0.00', loss_before: '0.00', loss_used: '0.00', loss_after: '0.00', tax: '0.00' },
    irrf_used: '0.15',
    irrf_carry: '0.00',
    carried_in: '0.00',
    stock_exempt: false,
    ...overrides,
  }
}

export function wallet(overrides: Partial<Schemas['WalletOut']> = {}): Schemas['WalletOut'] {
  return {
    id: 3,
    name: 'Aposentadoria',
    goal_amount: '100000.00',
    goal_month: '2030-12-01',
    current: '50000.00',
    left: '50000.00',
    progress: '50.00',
    months_left: 49,
    reached: false,
    past_deadline: false,
    ...overrides,
  }
}

export function treasury(overrides: Partial<Schemas['TreasuryOut']> = {}): Schemas['TreasuryOut'] {
  return {
    id: 1,
    kind: 'IPCA',
    maturity: '2035-05-15',
    label: 'Tesouro IPCA+ 2035',
    start: '2025-06-02',
    quantity: '1.5',
    unit_price: '2300.00',
    rate: '7.16',
    held: '1.5',
    status: 'ACTIVE',
    as_of: '2026-12-11',
    principal: '3450.00',
    gross: '3897.60',
    custody: '10.89',
    iof: '0.00',
    ir: '76.42',
    net: '3810.29',
    gross_return: '12.97',
    maturity_value: null,
    price: '2598.40',
    sales: [],
    coupons: [],
    broker_cnpj: null,
    wallet_id: null,
    ...overrides,
  }
}

export function treasuryHistory(overrides: Partial<Schemas['TreasuryHistoryOut']> = {}): Schemas['TreasuryHistoryOut'] {
  return {
    label: 'Tesouro IPCA+ 2035',
    points: [
      { date: '2026-12-10', pu_sell: '2590.00', rate_sell: '7.50' },
      { date: '2026-12-11', pu_sell: '2598.40', rate_sell: '7.46' },
    ],
    changes: { day: '0.32', month: '-1.20', year: '9.85' },
    ...overrides,
  }
}
