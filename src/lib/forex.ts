export const markets = {
  'EUR/USD': { name: 'Euro / US Dollar', price: 1.08462, digits: 5, change: 0.38, spread: 0.8, unit: 0.0001, flags: ['EU', 'US'] },
  'GBP/USD': { name: 'British Pound / US Dollar', price: 1.26834, digits: 5, change: -0.24, spread: 1.2, unit: 0.0001, flags: ['GB', 'US'] },
  'USD/JPY': { name: 'US Dollar / Japanese Yen', price: 149.825, digits: 3, change: 0.54, spread: 1.0, unit: 0.01, flags: ['US', 'JP'] },
  'AUD/USD': { name: 'Australian Dollar / US Dollar', price: 0.65824, digits: 5, change: 0.16, spread: 1.1, unit: 0.0001, flags: ['AU', 'US'] },
}

export type Pair = keyof typeof markets
export const pairs = Object.keys(markets) as Pair[]
export const actions = ['Hold', 'Buy', 'Sell', 'Undecided'] as const
export type Decision = (typeof actions)[number]
export type Signal = { id: string; pair: Pair; action: Decision; reason: string; confidence: number; observedAt: string }
export const periods = ['15M', '1H', '4H', '1D', '1W'] as const
export type Period = (typeof periods)[number]
export const intervalMinutes: Record<Period, number> = { '15M': 15, '1H': 60, '4H': 240, '1D': 1440, '1W': 10080 }
export const isPair = (value: unknown): value is Pair => typeof value === 'string' && pairs.some((pair) => pair === value)
export const isDecision = (value: unknown): value is Decision => actions.some((action) => action === value)
export const formatPrice = (pair: Pair, value: number) => value.toFixed(markets[pair].digits)

const sampleReasons: Record<Decision, string[]> = {
  Hold: ['Price is consolidating near resistance. Waiting for a confirmed breakout above the session high.', 'Price is holding inside the session range. Waiting for a clear breakout.'],
  Buy: ['Bullish momentum confirmed above the 20-period moving average.', 'A higher low formed and price closed above short-term resistance.'],
  Sell: ['Price rejected the resistance zone as short-term momentum weakened.', 'A close below the session range confirmed downside momentum.'],
  Undecided: ['Mixed momentum signals across the 1H and 4H timeframes.', 'Trend and volume disagree. More confirmation is needed.'],
}

export function demoSignals(pair: Pair, now: number): Signal[] {
  const shift = pairs.indexOf(pair)
  const cycle = ['Hold', 'Buy', 'Undecided', 'Sell', 'Hold', 'Buy', 'Sell', 'Undecided'] as const
  const anchor = Math.floor(now / 300000) * 300000
  return [0, 15, 30, 45, 60, 90, 105, 120].map((offset, index) => {
    const action = cycle[(index + shift) % cycle.length]
    return { id: `demo-${pair}-${index}`, pair, action, reason: sampleReasons[action][index >= 4 ? 1 : 0],
      confidence: [82, 91, 54, 76, 68, 87, 79, 51][(index + shift) % 8],
      observedAt: new Date(anchor - offset * 60000).toISOString() }
  })
}

export function candlesFor(pair: Pair, period: Period) {
  const market = markets[pair]
  const shift = pairs.indexOf(pair)
  const scale = [0.76, 1, 1.33, 1.75, 2.2][periods.indexOf(period)] * market.unit
  const profile = [-22, -25, -17, -20, -10, -13, -5, -8, -13, -3, -7, 4, 10, 6, 13, 7, 5, 0]
  const baseline = period === '1H' ? 0 : periods.indexOf(period) * 0.7
  return Array.from({ length: 53 }, (_, i) => {
    const step = i / 52 * (profile.length - 1)
    const low = Math.floor(step)
    const blend = profile[low] + ((profile[low + 1] ?? profile[low]) - profile[low]) * (step - low)
    const noise = Math.sin(i * 2.17 + shift + baseline) * 2.5
    const trend = market.change < 0 ? -1 : 1
    const close = i === 52 ? market.price : market.price + (blend * trend + noise) * scale
    const open = market.price + (blend * trend + Math.sin((i - 1) * 2.17 + shift + baseline) * 2.5 - Math.cos(i * 0.89) * 1.4) * scale
    return { close, open, high: Math.max(open, close) + (0.8 + Math.abs(Math.sin(i * 4)) * 2) * scale,
      low: Math.min(open, close) - (0.8 + Math.abs(Math.cos(i * 3)) * 2) * scale,
      volume: 8 + Math.abs(Math.sin(i * 2.33) + Math.cos(i * 0.61)) * 13 + (i % 13 === 0 ? 13 : 0) }
  })
}
