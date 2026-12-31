export const statCategories = [
  'Volatility',
  'Correlation',
  'Seasonality',
  'Win Rate',
  'Risk/Reward',
  'Spread/Liquidity',
  'Custom',
] as const
export type StatCategory = (typeof statCategories)[number]

export const patternTypes = [
  'Candlestick',
  'Chart Pattern',
  'Price Action',
  'Indicator Setup',
  'Market Structure',
  'Session Setup',
  'Custom',
] as const
export type PatternType = (typeof patternTypes)[number]

export const patternBiases = [
  'Bullish',
  'Bearish',
  'Neutral',
  'Reversal',
  'Continuation',
] as const
export type PatternBias = (typeof patternBiases)[number]

export const strategyDirections = ['Both', 'Buy', 'Sell'] as const
export type StrategyDirection = (typeof strategyDirections)[number]

export const strategyStatuses = ['Draft', 'Active', 'Paused'] as const
export type StrategyStatus = (typeof strategyStatuses)[number]

export const scopePairs = ['ALL', 'EUR/USD', 'GBP/USD', 'USD/JPY', 'AUD/USD'] as const
export type ScopePair = (typeof scopePairs)[number]

export const scopeTimeframes = ['ALL', '15M', '1H', '4H', '1D', '1W'] as const
export type ScopeTimeframe = (typeof scopeTimeframes)[number]

export type MarketStatItem = {
  id: string
  title: string
  pair: ScopePair
  category: StatCategory
  timeframe: ScopeTimeframe
  metricValue: string
  summary: string
  dataPoints?: unknown
  source?: string | null
  active: boolean
  updatedAt?: string
}

export type MarketPatternItem = {
  id: string
  name: string
  patternType: PatternType
  bias: PatternBias
  pairs: string
  timeframe: ScopeTimeframe
  howToRead: string
  entryRules?: string | null
  invalidationRules?: string | null
  confidenceWeight: number
  active: boolean
  updatedAt?: string
}

export type TradingStrategyItem = {
  id: string
  name: string
  pair: ScopePair
  timeframe: ScopeTimeframe
  direction: StrategyDirection
  status: StrategyStatus
  rules: string
  riskRules?: string | null
  conversationNote?: string | null
  updatedAt?: string
}

export type StrategyDraft = {
  name: string
  pair: ScopePair
  timeframe: ScopeTimeframe
  direction: StrategyDirection
  rules: string
  riskRules: string
  conversationNote: string
}

export const isOneOf = <T extends string>(options: readonly T[], value: unknown): value is T =>
  typeof value === 'string' && options.some((item) => item === value)
