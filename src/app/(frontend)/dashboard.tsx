'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { signOut } from './auth-actions'
import DemoTradingDesk, { MarketRecommendationPanel, Mt5DealsSection, useDemoDeskData } from './demo-trading-desk'
import KnowledgeBase from './knowledge-base'
import { BacktestComparisonDialog, MarketSearchBar, MyMarketsSection } from './markets-browser'
import { MarketSwitchConfirmDialog, type MarketSwitchGuards, type SwitchMarketRequest } from './use-market'
import StrategyChat from './strategy-chat'
import { useWorkspaceTheme, type Theme } from './workspace-theme'
import { Mt5Setup, useMt5Connection, useMt5Overview, type BacktestJob, type BacktestQueue, type BacktestResult, type BacktestSummary, type DemoBotActivityEntry, type Mt5CatalogItem, type Mt5Market, type Mt5Performance, type MyMarket } from './mt5'
import { actions, isDecision, isPair, markets, pairs, periods, type Decision, type Pair, type Period, type Signal } from '@/lib/forex'
import type { ScopePair } from '@/lib/knowledge'

const DEFAULT_SEED_SYMBOLS = ['EURUSDm', 'GBPUSDm', 'USDJPYm', 'AUDUSDm'] as const
const DEFAULT_FALLBACK_MARKETS: MyMarket[] = pairs.map((p) => ({ symbol: p, description: p }))

function myMarketsStorageKey(account: { server: string; loginTail: string; mode: string }): string {
  return `traider.myMarkets.${account.server.toLowerCase()}.${account.loginTail}.${account.mode}`
}

function readMyMarkets(key: string): MyMarket[] | null {
  try {
    const raw = window.localStorage.getItem(key)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return null
    const items = parsed.filter((item): item is MyMarket => Boolean(item && typeof item === 'object' && typeof (item as MyMarket).symbol === 'string' && (item as MyMarket).symbol.trim().length > 0))
    return items.length ? items.map((m) => ({ symbol: m.symbol.trim(), ...(typeof m.description === 'string' ? { description: m.description } : {}), ...(typeof m.category === 'string' ? { category: m.category } : {}) })) : null
  } catch {
    return null
  }
}

function writeMyMarkets(key: string, items: MyMarket[]) {
  try {
    window.localStorage.setItem(key, JSON.stringify(items))
  } catch {
    // Keep working in memory if storage is unavailable.
  }
}

function toDemoPair(symbol: string): Pair | null {
  if (isPair(symbol)) return symbol
  const upper = symbol.toUpperCase()
  for (const p of pairs) {
    if (upper.startsWith(p.replace('/', ''))) return p
  }
  return null
}

const paths = {
  logo: <><path d="M3 17l5-6 4 3 7-9"/><path d="M14 5h5v5M3 21h18"/></>,
  overview: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
  markets: <><path d="M6 3v3m0 7v8m6-18v8m0 7v3m6-18v2m0 8v8"/><path d="M4 6h4v7H4zm6 5h4v7h-4zm6-6h4v8h-4z"/></>,
  logs: <><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6m-6 4h6m-6 4h4"/></>,
  plug: <><path d="M8 3v5m8-5v5M6 8h12v3a6 6 0 0 1-12 0zm6 9v4m-2 0h4"/></>,
  chevron: <path d="m6 9 6 6 6-6"/>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
  external: <path d="M6 18 18 6M8 6h10v10"/>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  spark: <><path d="m12 2 2.5 6.5L21 11l-6.5 2.5L12 20l-2.5-6.5L3 11l6.5-2.5L12 2Z"/><path d="M20 16v6m-3-3h6"/></>,
  hold: <path d="M9 5v14m6-14v14"/>,
  buy: <path d="m4 16 7-7 4 4 5-7m-5 0h5v5"/>,
  sell: <path d="m4 8 7 7 4-4 5 7m-5 0h5v-5"/>,
  undecided: <><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1 .6-1.5 1-1.5 2m0 3h.01"/></>,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
  shield: <><path d="M12 3 4 6v5c0 5 4 8 8 10 4-2 8-5 8-10V6Zm-3 9 2 2 4-4"/></>,
  profile: <><circle cx="12" cy="8" r="3.5"/><path d="M5 20v-1a7 7 0 0 1 14 0v1"/></>,
  knowledge: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M8 7h8m-8 4h6"/></>,
  chat: <><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></>,
  theme: <path d="M20.5 14a8.5 8.5 0 0 1-10.5-10.5A8.5 8.5 0 1 0 20.5 14Z"/>,
  logout: <path d="M10 4H5v16h5m-1-8h11m-4-4 4 4-4 4"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
}

function Icon({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" className="shrink-0">{paths[name]}</svg>
}

const nav = [
  { name: 'Trade', icon: 'overview' },
  { name: 'Markets', icon: 'markets' },
  { name: 'Knowledge Base', icon: 'knowledge' },
  { name: 'Strategy Chat', icon: 'chat' },
  { name: 'Decision Log', icon: 'logs' },
  { name: 'MCP Connector', icon: 'plug' },
] as const
type View = (typeof nav)[number]['name']
type Source = 'bot' | 'shared'
const panel = 'min-w-0 rounded-[18px] border border-line bg-panel'
const secondary = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-line bg-[#3c3a37] px-3.5 text-sm font-semibold text-ink hover:border-violet/60 hover:bg-[#494642]'
const lightButton = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-(--workspace-line) bg-(--workspace-surface) px-3.5 text-sm font-semibold text-(--workspace-ink) hover:border-[#9471ca] hover:bg-(--workspace-hover)'
const actionTheme: Record<Decision, { icon: keyof typeof paths; color: string }> = {
  Hold: { icon: 'hold', color: 'border-amber/25 bg-[#30271f] text-amber' },
  Buy: { icon: 'buy', color: 'border-mint/25 bg-[#1a2d29] text-mint' },
  Sell: { icon: 'sell', color: 'border-rose/25 bg-[#33222d] text-rose' },
  Undecided: { icon: 'undecided', color: 'border-violet/25 bg-[#29223b] text-violet' },
}

function Flag({ code }: { code: string }) {
  return <svg aria-hidden="true" className="size-6 rounded-full border border-[#635b70]" viewBox="0 0 24 24">
    <rect width="24" height="24" fill={code === 'JP' ? '#faf4ed' : code === 'US' ? '#fbf4ec' : '#234483'}/>
    {code === 'EU' && Array.from({ length: 9 }, (_, i) => <circle key={i} cx={12 + 6 * Math.cos(i * Math.PI * 2 / 9)} cy={12 + 6 * Math.sin(i * Math.PI * 2 / 9)} r=".92" fill="#ffda63"/>)}
    {code === 'US' && <><path d="M0 3h24M0 8h24M0 13h24M0 18h24M0 23h24" stroke="#da5272" strokeWidth="2.8"/><path d="M0 0h13v12H0z" fill="#294785"/><path d="M3 4h.1m3 3h.1m3-3h.1m1 5h.1" stroke="#fff" strokeWidth="1.4" strokeLinecap="round"/></>}
    {code === 'JP' && <circle cx="12" cy="12" r="5.8" fill="#d64465"/>}
    {(code === 'GB' || code === 'AU') && <g transform={code === 'AU' ? 'scale(.58)' : undefined}><path d="m0 1 24 22M0 23 24 1" stroke="#fff" strokeWidth="5"/><path d="m0 1 24 22M0 23 24 1" stroke="#e45471" strokeWidth="1.8"/><path d="M12 0v24M0 12h24" stroke="#fff" strokeWidth="7"/><path d="M12 0v24M0 12h24" stroke="#e45471" strokeWidth="4"/></g>}
    {code === 'AU' && <path d="M17 8h2m-1-1v2m-4 7h3m-1.5-1.5v3m4-4h2" stroke="#fff"/>}
  </svg>
}

function PairFlags({ pair }: { pair: Pair }) {
  return <span className="flex shrink-0 -space-x-1.5">{markets[pair].flags.map((flag) => <Flag key={flag} code={flag}/>)}</span>
}

function Badge({ action }: { action: Decision }) {
  const theme = actionTheme[action]
  return <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-bold ${theme.color}`}><Icon name={theme.icon} size={13}/>{action}</span>
}

function utcTime(time: string | number) {
  return new Date(time).toISOString().slice(11, 16)
}

function Chart({ market, period }: { market: Mt5Market; period: Period }) {
  const [active, setActive] = useState<number | null>(null)
  const data = market.candles
  const last = data[data.length - 1]
  const price = (value: number) => value.toFixed(market.digits)
  const padding = 2 * 10 ** -market.digits
  const low = Math.min(...data.map((item) => item.low)) - padding
  const high = Math.max(...data.map((item) => item.high)) + padding
  const y = (price: number) => 13 + (high - price) / (high - low) * 166
  const step = 730 / data.length
  const x = (i: number) => 10 + (i + .5) * step
  const halfWidth = Math.min(7, step * .31)
  const volume = Math.max(1, ...data.map((item) => item.volume))
  const currentY = y(last.close)
  const candle = active === null ? null : data[active]
  const ticks = [...new Set(Array.from({ length: 6 }, (_, i) => Math.round(i * (data.length - 1) / 5)))]
  return <figure className="mt-3 min-w-0" aria-label={`${market.symbol} ${period} candlestick price chart`}>
    <div className="grid grid-cols-[minmax(0,1fr)_max-content] gap-2">
      <div className="relative min-w-0 border-b border-line">
        <svg viewBox="0 0 750 224" preserveAspectRatio="none" className="block h-[172px] w-full sm:h-[184px]" role="img" aria-label={`${market.symbol} last bar close ${price(last.close)}`}
          onPointerLeave={() => setActive(null)}
          onPointerMove={(event) => {
            const rect = event.currentTarget.getBoundingClientRect()
            setActive(Math.max(0, Math.min(data.length - 1, Math.floor(((event.clientX - rect.left) / rect.width * 750 - 10) / step))))
          }}>
          {[13, 54.5, 96, 137.5, 179, 224].map((line) => <path key={line} d={`M0 ${line}H750`} stroke="#615d57" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
          {ticks.map((i) => <path key={i} d={`M${x(i)} 0v224`} stroke="#615d57" strokeWidth="1" vectorEffect="non-scaling-stroke"/>)}
          {data.map((item, i) => {
            const color = item.close >= item.open ? '#48d7a7' : '#f57d98'
            const barVolume = Math.max(0, item.volume / volume * 33)
            return <g key={i}>
              <rect x={x(i) - halfWidth} y={224 - barVolume} width={halfWidth * 2} height={barVolume} rx="1" fill={color} fillOpacity=".24"/>
              <path d={`M${x(i)} ${y(item.high)}V${y(item.low)}`} stroke={color} strokeWidth="1" vectorEffect="non-scaling-stroke"/>
              <rect x={x(i) - halfWidth} y={Math.min(y(item.open), y(item.close))} width={halfWidth * 2} height={Math.max(1.4, Math.abs(y(item.open) - y(item.close)))} rx="1" fill={color}/>
            </g>
          })}
          <path d={`M0 ${currentY}H750`} stroke="#ba9bff" strokeWidth="1" strokeDasharray="4 4" vectorEffect="non-scaling-stroke"/>
          {active !== null && candle && <path d={`M${x(active)} 0v224`} stroke="#e1d7ef" strokeWidth="1" strokeDasharray="3 4" vectorEffect="non-scaling-stroke"/>}
        </svg>
        {candle && <span className="pointer-events-none absolute left-2 top-2 rounded-md border border-line bg-canvas px-2 py-1 font-mono text-xs text-ink">Close {price(candle.close)}</span>}
      </div>
      <div className="relative flex min-w-14 justify-end px-1.5 font-mono text-xs text-muted">
        <span aria-hidden="true" className="invisible">{price(high)}</span>
        {[0, 1, 2, 3, 4].map((i) => Math.abs((13 + i * 41.5) - currentY) > 26 && <span key={i} className="absolute right-1.5 -translate-y-1/2" style={{ top: `${(13 + i * 41.5) / 224 * 100}%` }}>{price(high - i * (high - low) / 4)}</span>)}
        <span className="absolute right-0 -translate-y-1/2 rounded bg-[#c1a4ff] px-1.5 py-0.5 font-semibold text-[#1c1231]" style={{ top: `${currentY / 224 * 100}%` }}>{price(last.close)}</span>
      </div>
    </div>
    <figcaption className="mt-2 mr-14 flex justify-between gap-1 font-mono text-xs text-muted">
      {ticks.map((i, index) => {
        const time = new Date(data[i].time * 1000)
        const label = period === '1D' || period === '1W' ? time.toISOString().slice(5, 10).replace('-', '/') : utcTime(time.getTime())
        return <span key={i} className={index % 2 === 1 && index !== ticks.length - 1 ? 'hidden sm:inline' : undefined}>{label}</span>
      })}
      <span className="sr-only">Times shown in UTC.</span>
    </figcaption>
  </figure>
}

function PerformanceCards({ data, message }: { data?: Mt5Performance | null; message: string }) {
  const money = (value: number) => data ? `${new Intl.NumberFormat(undefined, {
    minimumFractionDigits: data.digits, maximumFractionDigits: data.digits,
  }).format(value)} ${data.currency}` : '—'
  const metrics = [
    { label: 'Overall earned', icon: 'overview', value: data ? money(data.earned) : '—', detail: 'Net closed-position profit or loss', color: data && data.earned < 0 ? 'text-rose' : 'text-mint' },
    { label: 'Overall win rate', icon: 'buy', value: data?.closed ? `${(data.wins / data.closed * 100).toFixed(1)}%` : '—', detail: data?.closed ? `${data.wins} wins / ${data.closed} closed positions` : 'No closed positions to compare', color: 'text-violet' },
    { label: 'Highest earned', icon: 'spark', value: data && data.highest !== null ? money(data.highest) : '—', detail: 'Best single closed position', color: 'text-mint' },
  ] as const
  return <section className="mb-4" aria-labelledby="performance-heading">
    <div className="mb-3 flex flex-wrap items-baseline justify-between gap-1 text-(--workspace-ink)"><h2 id="performance-heading" className="font-display text-xl font-bold">Account performance</h2><p className="text-sm text-(--workspace-muted)">All symbols · MT5 history</p></div>
    {data ? <div className="grid gap-3 sm:grid-cols-3">{metrics.map(({ label, icon, value, detail, color }) => <div key={label} className={`${panel} p-3`}>
      <div className="flex items-center gap-2 text-sm font-semibold text-muted"><span className="grid size-8 shrink-0 place-items-center rounded-lg border border-violet/20 bg-[#272137] text-violet"><Icon name={icon} size={16}/></span>{label}</div>
      <p className={`mt-2 font-display text-xl leading-tight font-bold tracking-tight wrap-break-word ${value === '—' ? 'text-muted' : color}`}>{value}</p>
      <p className="mt-1 text-sm text-muted">{detail}</p>
    </div>)}</div> : <p className={`${panel} px-3 py-3 text-sm text-muted`} role="status">{message}</p>}
    {data && <p className="mt-2 text-sm text-(--workspace-muted)">{data.closed ? 'Includes commissions, swap and fees reported on the position’s deals. Excludes deposits, withdrawals and open positions.' : 'MT5 returned no fully closed positions. Win rate and highest earned will appear when there is eligible trade history.'}</p>}
  </section>
}

function CurrentDecision({
  signal,
  botEntry,
  source,
  openLog,
  error,
  connected,
}: {
  signal?: Signal
  botEntry?: DemoBotActivityEntry
  source: Source
  openLog: () => void
  error: string
  connected: boolean
}) {
  return <section className={`${panel} flex flex-1 flex-col p-2.5`} aria-labelledby="current-heading">
    <h2 id="current-heading" className="px-1.5 pb-2 font-display text-xl font-bold tracking-tight">Status</h2>
    <div className="flex flex-1 flex-col rounded-xl border border-white/10 bg-[#44423f] px-3 pt-2.5">
      <p className="flex items-center gap-2 text-sm font-semibold"><span className={`size-2 shrink-0 rounded-full ${connected ? 'bg-mint' : 'bg-amber'}`} aria-hidden="true"/>{connected ? 'MT5 connected' : 'MT5 disconnected'}</p>
      <div className="mt-2 border-t border-white/15 pt-2">
        <p className="text-sm text-muted">{source === 'bot' ? 'Latest bot activity' : 'Latest shared decision'}</p>
        {source === 'bot' ? (
          botEntry ? <>
            <p className="mt-2 text-sm font-bold text-ink">{botEntry.event}{botEntry.side ? ` · ${botEntry.side}` : ''}</p>
            <p className="mt-1 text-sm leading-relaxed text-muted wrap-break-word">{botEntry.reason}</p>
            <p className="mt-1 font-mono text-xs text-muted">{new Date(botEntry.time * 1000).toISOString().slice(11, 19)} UTC</p>
          </> : (
            <p className="mt-2 text-sm leading-relaxed text-muted">
              {connected ? 'No bot activity recorded yet. Start the bridge bot on a GOOD market to log live events.' : 'Connect MetaTrader 5 to view real bot activity.'}
            </p>
          )
        ) : (
          signal ? <>
            <div className="mt-2"><Badge action={signal.action}/></div>
            <p className="mt-2 text-sm leading-relaxed text-muted wrap-break-word">{signal.reason}</p>
          </> : <p className="mt-2 text-sm leading-relaxed text-muted">{error || 'No shared decision is available for this market yet.'}</p>
        )}
      </div>
      <div className="mt-auto flex justify-end"><button type="button" onClick={openLog} className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-ink underline-offset-4 hover:underline">View all history <Icon name="arrow" size={16}/></button></div>
    </div>
  </section>
}

function AccountMetric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <div className="min-w-0">
    <dt className="mb-1.5 text-sm font-semibold text-(--workspace-ink)">{label}</dt>
    <dd title={detail} className="flex min-h-9 items-center rounded-lg bg-[#494642] px-3 py-1.5 font-display text-base font-bold wrap-anywhere text-white">{value}</dd>
  </div>
}

function DecisionLog({
  source,
  botEntries,
  rows,
  filter,
  setFilter,
  full,
  onExpand,
  loading,
  error,
  now,
  connected,
}: {
  source: Source
  botEntries: DemoBotActivityEntry[]
  rows: Signal[]
  filter: Decision | 'All'
  setFilter: (value: Decision | 'All') => void
  full: boolean
  onExpand: () => void
  loading: boolean
  error: string
  now: number
  connected: boolean
}) {
  const filtered = filter === 'All' ? rows : rows.filter((signal) => signal.action === filter)
  const visible = full ? filtered : filtered.slice(0, 4)
  const visibleBot = full ? botEntries : botEntries.slice(0, 4)

  if (source === 'bot') {
    return <section className={panel} aria-labelledby="log-heading">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg border border-violet/25 bg-[#28223a] text-violet"><Icon name="logs" size={18}/></div>
          <div>
            <h2 id="log-heading" className="font-display text-[19px] font-bold leading-tight">Bot Activity Log</h2>
            <p className="mt-0.5 text-sm text-muted">Real events reported by the MT5 bridge bot. No simulated decisions are shown.</p>
          </div>
        </div>
      </div>
      {!connected || !visibleBot.length ? (
        <p role="status" className="border-t border-line px-5 py-6 text-sm text-muted">
          {!connected
            ? 'Connect MetaTrader 5 via MCP Connector to view real bot activity.'
            : 'No bot activity recorded yet. Start the bridge bot on a GOOD market to see opens, closes, skips, and errors.'}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-sm">
            <thead className="border-y border-line bg-[#1c1a28] text-muted">
              <tr>
                <th className="w-[120px] py-3 pl-5 font-medium">Time (UTC)</th>
                <th className="w-[130px] px-2 py-3 font-medium">Event</th>
                <th className="w-[80px] px-2 py-3 font-medium">Side</th>
                <th className="px-2 py-3 pr-5 font-medium">Reason</th>
              </tr>
            </thead>
            <tbody>
              {visibleBot.map((entry) => {
                const tone = entry.level === 'error' ? 'text-rose' : entry.level === 'warn' ? 'text-amber' : 'text-ink'
                return <tr key={entry.id} className="border-b border-line/75 last:border-b-0">
                  <td className="py-3 pl-5 font-mono text-xs text-muted">{new Date(entry.time * 1000).toISOString().slice(11, 19)}</td>
                  <td className={`px-2 py-3 font-semibold ${tone}`}>{entry.event}</td>
                  <td className="px-2 py-3 font-mono text-xs text-muted">{entry.side ?? '—'}</td>
                  <td className="px-2 py-3 pr-5 leading-snug text-muted wrap-break-word">{entry.reason}</td>
                </tr>
              })}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-3 border-t border-line px-5 text-sm text-muted">
        <span>{visibleBot.length} of {botEntries.length} events</span>
        {!full && <button onClick={onExpand} className="inline-flex min-h-11 items-center gap-2 font-semibold text-violet hover:underline">View full log <Icon name="arrow" size={15}/></button>}
      </div>
    </section>
  }

  return <section className={panel} aria-labelledby="log-heading">
    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
      <div className="flex items-center gap-3"><div className="grid size-9 shrink-0 place-items-center rounded-lg border border-violet/25 bg-[#28223a] text-violet"><Icon name="logs" size={18}/></div><div><h2 id="log-heading" className="font-display text-[19px] font-bold leading-tight">Shared Decision Log</h2><p className="mt-0.5 text-sm text-muted">Published decisions from the shared database feed.</p></div></div>
      <label className="relative flex items-center"><span className="sr-only">Filter by decision</span><select className={`${secondary} appearance-none pr-9`} value={filter} onChange={(e) => setFilter(isDecision(e.target.value) ? e.target.value : 'All')}><option value="All">All decisions</option>{actions.map((action) => <option key={action}>{action}</option>)}</select><span className="pointer-events-none absolute right-2.5 text-muted"><Icon name="chevron" size={15}/></span></label>
    </div>
    {loading || error || !visible.length ? <p role="status" className="border-t border-line px-5 py-6 text-sm text-muted">{loading ? 'Checking shared decisions…' : error || 'No shared decisions match this view.'}</p> :
      <table className="w-full table-fixed text-left text-sm">
        <thead className="border-y border-line bg-[#1c1a28] text-muted">
          <tr><th className="w-[90px] py-3 pl-4 font-medium sm:w-[135px] sm:pl-5">Time <span className="hidden lg:inline">(UTC)</span></th><th className="hidden w-[120px] px-2 py-3 font-medium sm:table-cell">Market</th><th className="w-[105px] px-1 py-3 font-medium sm:w-[137px] sm:px-2">Decision</th><th className="px-2 py-3 pr-5 font-medium">Reasoning</th></tr>
        </thead>
        <tbody>{visible.map((signal) => <tr key={signal.id} className="border-b border-line/75 last:border-b-0">
          <td className="py-3 pl-4 font-mono text-sm text-muted sm:pl-5"><time dateTime={now ? signal.observedAt : undefined} title={now ? signal.observedAt : undefined}>{now ? utcTime(signal.observedAt) : '—'}</time>{now && signal.observedAt.slice(0, 10) !== new Date(now).toISOString().slice(0, 10) && <span className="block break-all">{signal.observedAt.slice(0, 10)}</span>}</td>
          <td className="hidden px-2 py-3 font-semibold sm:table-cell">{signal.pair}</td><td className="px-1 py-3 sm:px-2"><Badge action={signal.action}/></td><td className="py-3 pr-5 pl-2 leading-snug text-muted wrap-break-word">{signal.reason}</td>
        </tr>)}</tbody>
      </table>}
    <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-3 border-t border-line px-5 text-sm text-muted"><span>{visible.length} of {filtered.length} decisions</span>{!full && <button onClick={onExpand} className="inline-flex min-h-11 items-center gap-2 font-semibold text-violet hover:underline">View full log <Icon name="arrow" size={15}/></button>}</div>
  </section>
}

function GenericConnector() {
  const [origin, setOrigin] = useState('')
  const [status, setStatus] = useState('')
  useEffect(() => { setOrigin(window.location.origin) }, [])
  const endpoint = `${origin}/api/mcp`
  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); setStatus('Copied to clipboard.') }
    catch { setStatus('Clipboard unavailable. Select and copy the text manually.') }
  }
  const config = JSON.stringify({ mcpServers: { pipline: { url: endpoint } } }, null, 2)
  return <div className="grid gap-4 xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
    <section className={`${panel} p-5 sm:p-6`}>
      <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-display text-xl font-bold">Server connection</h2><span className="rounded-md border border-violet/25 bg-[#29213d] px-2.5 py-1 text-xs font-bold text-violet">READ ONLY</span></div>
      <p className="mt-2 text-sm leading-relaxed text-muted">Add Pipline as a remote MCP server in a platform that supports Streamable HTTP and OAuth.</p>
      <div className="mt-5 flex min-w-0 flex-wrap items-end gap-2"><label className="min-w-0 flex-1 text-sm text-muted">Server URL<input readOnly value={endpoint} className="mt-2 block min-h-11 w-full rounded-lg border border-line bg-canvas px-3 font-mono text-sm text-ink" onFocus={(e) => e.currentTarget.select()}/></label><button className={secondary} onClick={() => copy(endpoint)}><Icon name="copy" size={16}/> Copy URL</button></div>
      <div className="mt-4 flex items-center justify-between gap-2"><h3 className="text-sm font-semibold">Example client configuration</h3><button className={secondary} onClick={() => copy(config)}><Icon name="copy" size={16}/> Copy JSON</button></div>
      <pre className="mt-2 overflow-auto rounded-lg border border-line bg-canvas p-4 font-mono text-sm text-violet">{config}</pre>
      <p className="mt-3 min-h-5 text-sm text-mint" role="status">{status}</p>
    </section>
    <section className={`${panel} p-5 sm:p-6`}>
      <h2 className="font-display text-xl font-bold">Available tools</h2>
      <div className="mt-4 grid gap-3">{[
        ['list_markets', 'Lists supported currency pairs and decision states.'],
        ['get_decision_log', 'Reads the reasons, confidence and timestamps for a selected pair. Pass source: "demo" for simulated examples.'],
        ['get_market_stats', 'Reads active forex statistics inserted in the Knowledge Base.'],
        ['get_market_patterns', 'Reads active market reading patterns, entry rules, and invalidation rules.'],
        ['get_trading_strategies', 'Reads active pre-trade strategies saved from Strategy Chat.'],
        ['save_trading_strategy', 'Saves a new strategy draft into TrAIder for review before trading.'],
      ].map(([name, description]) => <div key={name} className="rounded-lg border border-line bg-[#1d1a2a] p-3"><code className="font-mono text-sm text-violet">{name}</code><p className="mt-1 text-sm leading-relaxed text-muted">{description}</p></div>)}</div>
      <p className="mt-4 text-sm leading-relaxed text-muted">Authorize with a Payload admin account when prompted. The connector reads only decisions marked “Share publicly” or explicitly requested demo data. It cannot place orders.</p>
      <a href="/admin" className={`${secondary} mt-4`}>Open Payload Admin <Icon name="external" size={16}/></a>
    </section>
  </div>
}

function Sidebar({ view, setView, connected }: { view: View; setView: (view: View) => void; connected: boolean }) {
  const items = connected ? nav : nav.filter(({ name }) => name !== 'Markets')
  return <aside className="min-w-0 lg:sticky lg:top-5 lg:max-h-[calc(100dvh-2.5rem)] lg:self-start lg:overflow-y-auto lg:pt-6">
    <nav aria-label="Workspace" className="flex flex-wrap gap-2 lg:flex-col">
      {items.map(({ name, icon }) => <button key={name} type="button" aria-current={view === name ? 'page' : undefined} onClick={() => setView(name)} className={`flex min-h-11 items-center gap-2 rounded-lg border px-2.5 text-left text-sm font-semibold ${view === name ? 'border-[#d4c1f6] bg-[#eae0fc] text-[#392066]' : 'border-(--workspace-line) bg-(--workspace-surface) text-(--workspace-ink) hover:border-[#af96d8] hover:bg-(--workspace-hover)'}`}><Icon name={icon} size={17}/>{name}</button>)}
    </nav>
  </aside>
}

const profileItems = [
  { label: 'Account Details', icon: 'profile' },
  { label: 'AI Models', icon: 'spark' },
  { label: 'Theme', icon: 'theme' },
  { label: 'Settings', icon: 'markets' },
  { label: 'About', icon: 'info' },
] as const

function DecisionSource({ source, onChange, className = '' }: { source: Source; onChange: (source: Source) => void; className?: string }) {
  return <select aria-label="Decision source" className={`${lightButton} ${className}`} value={source} onChange={(event) => onChange(event.target.value === 'shared' ? 'shared' : 'bot')}>
    <option value="bot">Bot activity log</option><option value="shared">Shared feed</option>
  </select>
}

function ProfileMenu({ displayName, account, connected, openSetup, theme, setTheme, source, onSourceChange }: {
  displayName?: string
  account: ReturnType<typeof useMt5Connection>['connection']['account']
  connected: boolean
  openSetup: () => void
  theme: Theme
  setTheme: (theme: Theme) => void
  source: Source
  onSourceChange: (source: Source) => void
}) {
  const [open, setOpen] = useState(false)
  const [section, setSection] = useState<(typeof profileItems)[number]['label']>('Account Details')
  const wrapper = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const profileName = displayName || 'Trading account'
  const initials = displayName ? displayName.trim().split(/\s+/).slice(0, 2).map((word) => Array.from(word)[0]).join('').toUpperCase() : ''

  useEffect(() => {
    if (!open) return
    const closeOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !wrapper.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [open])

  const row = 'flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-left text-sm font-semibold hover:bg-(--workspace-hover)'
  return <div ref={wrapper} className="relative shrink-0" onBlur={(event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
  }} onKeyDown={(event) => {
    if (event.key === 'Escape' && open) { event.preventDefault(); setOpen(false); trigger.current?.focus() }
  }}>
    <button ref={trigger} type="button" aria-label="Profile" aria-expanded={open} aria-controls="profile-options" onClick={() => setOpen(!open)}
      className="grid size-12 place-items-center rounded-full border border-[#d4c1f6] bg-[#efe6ff] text-sm font-bold text-[#392066] hover:bg-[#e3d2ff] aria-expanded:bg-[#e3d2ff]">
      {initials || <Icon name="profile" size={22}/>}
    </button>
    <div id="profile-options" hidden={!open} className="absolute top-full right-0 z-20 mt-2 w-56 max-w-[calc(100vw-2rem)] rounded-xl border border-(--workspace-line) bg-(--workspace-surface) p-1.5 text-(--workspace-ink) shadow-lg">
      <ul aria-label="Profile options">
        {profileItems.map(({ label, icon }) => <li key={label}><button type="button" className={row} onClick={() => {
          setSection(label)
          setOpen(false)
          dialog.current?.showModal()
        }}><Icon name={icon} size={17}/>{label}</button></li>)}
        <li className="mt-1 border-t border-(--workspace-line) pt-1">
          <form action={signOut}><button type="submit" className={`${row} text-(--workspace-danger)`}><Icon name="logout" size={17}/>Sign-out</button></form>
        </li>
      </ul>
    </div>
    <dialog ref={dialog} aria-labelledby="profile-dialog-title" onClose={() => trigger.current?.focus()}
      className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-2xl border border-(--workspace-line) bg-(--workspace-surface) p-5 text-(--workspace-ink) shadow-xl backdrop:bg-black/55 sm:p-6">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 id="profile-dialog-title" className="font-display text-2xl font-bold tracking-tight">{section}</h2>
        <button type="button" aria-label="Close dialog" onClick={() => dialog.current?.close()} className={`${lightButton} size-11 shrink-0 px-0`}><Icon name="close" size={19}/></button>
      </div>
      {section === 'Account Details' && <div className="space-y-4 text-sm">
        {connected && account && <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-(--workspace-line) px-3 py-2.5">
          <p className={`flex items-center gap-2 font-semibold ${theme === 'dark' ? 'text-mint' : 'text-[#146c53]'}`}><span className={`size-2 shrink-0 rounded-full ${theme === 'dark' ? 'bg-mint' : 'bg-[#198765]'}`} aria-hidden="true"/> MCP connected · MetaTrader 5</p>
          <span className={`rounded-md border px-2 py-0.5 text-xs font-bold ${account.mode === 'real'
            ? (theme === 'dark' ? 'border-amber/30 bg-[#33291e] text-amber' : 'border-[#d6a45b] bg-[#fff4e3] text-[#855100]')
            : (theme === 'dark' ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-[#7ec5ad] bg-[#e6f6f0] text-[#146c53]')}`}>{account.mode === 'real' ? 'REAL ACCOUNT' : 'DEMO ACCOUNT'}</span>
        </div>}
        <dl className="divide-y divide-(--workspace-line) text-sm">
          {[['Profile', profileName], ['Broker', connected && account ? account.company : 'No broker connected'], ['Trading platform', 'MetaTrader 5'],
            ...(connected && account ? [['MT5 server', account.server], ['MT5 account', `Ending in ${account.loginTail}`]] : [])].map(([label, value]) =>
            <div key={label} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 py-3"><dt className="text-(--workspace-muted)">{label}</dt><dd className="text-right font-semibold wrap-anywhere">{value}</dd></div>)}
        </dl>
        {connected && account && <p className="text-sm leading-relaxed text-(--workspace-muted)">{account.mode === 'demo' ? 'Real accounts are blocked from order execution. Demo orders require --allow-demo-trading on the bridge.' : 'Real account connected: order execution is permanently disabled.'}</p>}
        <button type="button" className={`${lightButton} w-full`} onClick={() => { dialog.current?.close(); openSetup() }}>Manage connection</button>
      </div>}
      {section === 'AI Models' && <p className="text-sm leading-relaxed text-(--workspace-muted)">No autonomous AI model is configured. Execution uses fixed, backtest-gated rules inside the MT5 bridge, and the Decision Log shows real bot activity or shared database records.</p>}
      {section === 'Theme' && <fieldset className="space-y-2">
        <legend className="mb-3 text-sm text-(--workspace-muted)">Choose a theme for this session.</legend>
        {(['light', 'dark'] as const).map((option) => <label key={option} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border border-(--workspace-line) px-3 text-sm font-semibold capitalize has-checked:border-[#9471ca] has-checked:bg-(--workspace-hover)">
          <input type="radio" name="workspace-theme" value={option} checked={theme === option} onChange={() => setTheme(option)} className="size-4 accent-[#8358c4]"/>{option}
        </label>)}
      </fieldset>}
      {section === 'Settings' && <div className="space-y-2 text-sm">
        <p className="font-semibold">Decision source</p>
        <DecisionSource source={source} onChange={onSourceChange} className="w-full"/>
        <p className="text-(--workspace-muted)">Applies to Status and the Decision Log for this session.</p>
      </div>}
      {section === 'About' && <p className="text-sm leading-relaxed text-(--workspace-muted)">TrAIder is a demo-account learning workspace for monitoring MetaTrader 5 data, running strategy backtests, and reviewing real bot activity. Real accounts are permanently read-only.</p>}
    </dialog>
  </div>
}

export default function HomePage({ displayName }: { displayName?: string }) {
  const [selectedView, setView] = useState<View>('Trade')
  const [theme, setTheme] = useWorkspaceTheme()
  const [pair, setPair] = useState<string>('EUR/USD')
  const [myMarkets, setMyMarkets] = useState<MyMarket[]>(DEFAULT_FALLBACK_MARKETS)
  const [period, setPeriod] = useState<Period>('1H')
  const [source, setSource] = useState<Source>('bot')
  const [filter, setFilter] = useState<Decision | 'All'>('All')
  const [now, setNow] = useState(0)
  const [feed, setFeed] = useState<{ pair: string; rows: Signal[]; error: string } | null>(null)
  const main = useRef<HTMLElement>(null)
  const mt5 = useMt5Connection()
  const connected = mt5.connection.state === 'connected'
  const account = mt5.connection.account
  const marketSymbols = myMarkets.map((m) => m.symbol)
  const desk = useDemoDeskData(connected, mt5.readDemoState, mt5.getMarketRecommendations, connected ? marketSymbols : undefined)
  const view = !connected && selectedView === 'Markets' ? 'Trade' : selectedView
  const overview = useMt5Overview(connected && view === 'Trade', pair, period, mt5.readOverview)
  const mt5Market = overview?.data?.market
  const mt5Message = overview?.error || (overview ? 'This data is not available from MT5 yet.' : 'Reading data from your connected MT5 account…')
  const storageKey = connected && account ? myMarketsStorageKey(account) : null

  useEffect(() => {
    if (!connected || !account || !storageKey) {
      setMyMarkets(DEFAULT_FALLBACK_MARKETS)
      return
    }
    const stored = readMyMarkets(storageKey)
    if (stored && stored.length > 0) {
      setMyMarkets(stored)
      if (!stored.some((m) => m.symbol === pair)) setPair(stored[0].symbol)
      return
    }
    const controller = new AbortController()
    void (async () => {
      try {
        const seeded: MyMarket[] = []
        for (const sym of DEFAULT_SEED_SYMBOLS) {
          const res = await mt5.listMt5Markets({ search: sym, category: 'All', page: 1 }, controller.signal)
          const exact = res.markets.find((item) => item.symbol === sym)
          if (exact) seeded.push({ symbol: exact.symbol, description: exact.description, category: exact.category })
        }
        if (controller.signal.aborted) return
        const next = seeded.length > 0 ? seeded : DEFAULT_SEED_SYMBOLS.map((sym) => ({ symbol: sym }))
        setMyMarkets(next)
        writeMyMarkets(storageKey, next)
        setPair(next[0].symbol)
      } catch {
        if (!controller.signal.aborted) {
          const fallback = DEFAULT_SEED_SYMBOLS.map((sym) => ({ symbol: sym }))
          setMyMarkets(fallback)
          setPair(fallback[0].symbol)
        }
      }
    })()
    return () => controller.abort()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected, storageKey])

  const openPositionSymbols = new Set((desk.state?.positions ?? []).map((p) => p.symbol))
  const unavailableSymbols = new Set(desk.recs?.skippedUnoffered ?? [])
  const activeBotSymbol = desk.state?.symbol ?? null
  const [switchRequest, setSwitchRequest] = useState<SwitchMarketRequest | null>(null)
  const [switchBusy, setSwitchBusy] = useState(false)
  const [switchNotice, setSwitchNotice] = useState('')
  const [backtestJob, setBacktestJob] = useState<BacktestJob>({ status: 'idle', progress: 0, stage: '', symbol: null })
  const [backtestQueueState, setBacktestQueueState] = useState<BacktestQueue | undefined>(undefined)
  const [backtestSummary, setBacktestSummary] = useState<BacktestSummary | undefined>(undefined)
  const [backtestResults, setBacktestResults] = useState<Record<string, BacktestResult>>({})
  const [backtestResearchResults, setBacktestResearchResults] = useState<Record<string, BacktestResult>>({})
  const [backtestQueue, setBacktestQueue] = useState<string[]>([])
  const [backtestNotice, setBacktestNotice] = useState('')
  const [researchEquityInput, setResearchEquityInput] = useState('')
  const [compareResult, setCompareResult] = useState<BacktestResult | null>(null)
  const [strategyBusy, setStrategyBusy] = useState(false)

  function parsedResearchEquity(): number | undefined {
    const val = Number(researchEquityInput)
    return Number.isFinite(val) && val > 0 ? val : undefined
  }

  const refreshBacktestStatus = useCallback(async (signal?: AbortSignal) => {
    if (!connected) return null
    try {
      const data = await mt5.getBacktestStatus(signal)
      setBacktestJob(data.job)
      setBacktestQueueState(data.queue)
      setBacktestSummary(data.summary)
      setBacktestResults(data.results)
      setBacktestResearchResults(data.researchResults ?? {})
      return data
    } catch (err) {
      if (err instanceof Error && err.message === 'UPDATE_BRIDGE_REQUIRED') {
        setBacktestNotice('Update your bridge to v2.8.0 to run market backtests.')
      }
      return null
    }
  }, [connected, mt5.getBacktestStatus])

  useEffect(() => {
    if (!connected) {
      setBacktestJob({ status: 'idle', progress: 0, stage: '', symbol: null })
      setBacktestQueueState(undefined)
      setBacktestSummary(undefined)
      setBacktestResults({})
      setBacktestResearchResults({})
      setBacktestQueue([])
      return
    }
    const controller = new AbortController()
    void refreshBacktestStatus(controller.signal)
    return () => controller.abort()
  }, [connected, refreshBacktestStatus])

  useEffect(() => {
    if (!connected || (backtestJob.status !== 'running' && backtestQueueState?.status !== 'running')) return
    const controller = new AbortController()
    const timer = window.setInterval(() => {
      void refreshBacktestStatus(controller.signal).then((data) => {
        if (data && data.job.status === 'completed') {
          if (data.job.result && backtestQueue.length === 0 && data.queue?.status !== 'running') {
            setCompareResult(data.job.result)
          }
          void desk.refresh(AbortSignal.timeout(10000))
          void desk.refreshRecs(AbortSignal.timeout(15000))
        }
      })
    }, 1000)
    return () => {
      window.clearInterval(timer)
      controller.abort()
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected, backtestJob.status, backtestQueueState?.status, refreshBacktestStatus])

  async function runSingleBacktest(symbol: string) {
    if (!connected) return
    setBacktestNotice('')
    try {
      const res = await mt5.startMarketBacktest(symbol, parsedResearchEquity())
      if (res.status === 'started') {
        setBacktestJob({ jobId: res.jobId, symbol, status: 'running', progress: 2, stage: 'Starting…' })
        return
      }
      setBacktestNotice(res.message || `Could not start backtest (${res.status}).`)
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to start backtest.')
    }
  }

  async function runBacktestAllBroker() {
    if (!connected) return
    setBacktestQueue([])
    setBacktestNotice('')
    try {
      const res = await mt5.startAllMarketsBacktest(parsedResearchEquity())
      if (res.status === 'started') {
        setBacktestQueueState(res.queue)
        setBacktestJob({ symbol: 'Queue', status: 'running', progress: 2, stage: `Queued ${res.total ?? 0} MT5 symbols` })
        await refreshBacktestStatus()
        return
      }
      setBacktestNotice(res.message || `Could not start all-markets backtest (${res.status}).`)
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to start all-markets backtest.')
    }
  }

  async function handlePauseQueue() {
    try {
      await mt5.pauseBacktestQueue()
      await refreshBacktestStatus()
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to pause queue.')
    }
  }

  async function handleResumeQueue() {
    try {
      const res = await mt5.resumeBacktestQueue()
      if (res.status === 'resumed') {
        setBacktestQueueState(res.queue)
        await refreshBacktestStatus()
      } else {
        setBacktestNotice(res.message || `Could not resume queue (${res.status}).`)
      }
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to resume queue.')
    }
  }

  function runBacktestAll() {
    const queue = myMarkets.map((m) => m.symbol).filter((s) => !unavailableSymbols.has(s)).slice(0, 20)
    if (queue.length === 0) return
    const [first, ...rest] = queue
    setBacktestQueue(rest)
    void runSingleBacktest(first)
  }

  useEffect(() => {
    if (!connected || backtestJob.status === 'running' || backtestQueue.length === 0) return
    if (backtestJob.status === 'canceled') {
      setBacktestQueue([])
      return
    }
    const [next, ...rest] = backtestQueue
    setBacktestQueue(rest)
    void runSingleBacktest(next)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connected, backtestJob.status, backtestQueue.length])

  async function handleCancelBacktest() {
    setBacktestQueue([])
    try {
      await mt5.cancelBacktest()
      await refreshBacktestStatus()
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to cancel backtest.')
    }
  }

  async function handleUseStrategy(symbol: string, strategyId: string) {
    setStrategyBusy(true)
    setBacktestNotice('')
    try {
      if (activeBotSymbol && activeBotSymbol !== symbol) {
        const symRes = await mt5.setDemoSymbol(symbol)
        if (symRes.status !== 'ok') {
          setBacktestNotice(symRes.message || `Could not switch symbol to ${symbol}.`)
          return
        }
        setPair(symbol)
      }
      const res = await mt5.setDemoStrategy(strategyId)
      setBacktestNotice(res.message || (res.status === 'ok' ? 'Active strategy updated. Bot stays stopped.' : `Could not switch strategy (${res.status}).`))
      setCompareResult(null)
      await Promise.all([
        desk.refresh(AbortSignal.timeout(10000)),
        desk.refreshRecs(AbortSignal.timeout(15000)),
      ])
    } catch (error) {
      setBacktestNotice(error instanceof Error ? error.message : 'Failed to switch strategy.')
    } finally {
      setStrategyBusy(false)
    }
  }
  const switchGuards: MarketSwitchGuards = {
    connected,
    isDemo: (desk.state?.mode ?? account?.mode) === 'demo',
    botRunning: Boolean(connected && desk.state?.bot.running),
    botOpenPositions: desk.state?.botOpenPositions ?? 0,
    busy: switchBusy,
  }

  async function confirmSwitchMarket() {
    if (!switchRequest) return
    const req = switchRequest
    setSwitchBusy(true)
    try {
      const res = await mt5.setDemoSymbol(req.symbol)
      if (res.status === 'ok') {
        if (req.fromSearch) {
          addMarket({
            symbol: req.symbol,
            description: req.description ?? req.symbol,
            category: req.category ?? 'Other',
            tradeAllowed: true,
            open: req.open ?? true,
          })
        }
        setPair(req.symbol)
        setSwitchNotice(res.message || `Switched active market to ${req.symbol}. Bot stays stopped.`)
        setSwitchRequest(null)
        await Promise.all([
          desk.refresh(AbortSignal.timeout(10000)),
          desk.refreshRecs(AbortSignal.timeout(15000)),
        ])
      } else {
        setSwitchNotice(res.message || `Unable to switch market (${res.status}).`)
        setSwitchRequest(null)
      }
    } catch (error) {
      setSwitchNotice(error instanceof Error ? error.message : 'Market switch failed.')
      setSwitchRequest(null)
    } finally {
      setSwitchBusy(false)
    }
  }

  function addMarket(item: Mt5CatalogItem) {
    setMyMarkets((prev) => {
      if (prev.some((m) => m.symbol === item.symbol)) return prev
      const next = [...prev, { symbol: item.symbol, description: item.description, category: item.category }]
      if (storageKey) writeMyMarkets(storageKey, next)
      return next
    })
  }

  function removeMarket(symbol: string): string | null {
    if (myMarkets.length <= 1) return 'Keep at least one market in My markets.'
    if (activeBotSymbol && activeBotSymbol === symbol) return `Cannot remove ${symbol}: it is the bot’s active trading market. Switch the bot market first.`
    if (openPositionSymbols.has(symbol)) return `Cannot remove ${symbol}: there is an open MT5 position on this market.`
    const next = myMarkets.filter((m) => m.symbol !== symbol)
    setMyMarkets(next)
    if (storageKey) writeMyMarkets(storageKey, next)
    if (pair === symbol && next.length > 0) setPair(next[0].symbol)
    return null
  }

  useEffect(() => {
    setView((current) => current === (connected ? 'MCP Connector' : 'Markets') ? 'Trade' : current)
  }, [connected])

  useEffect(() => {
    setNow(Date.now())
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    if (source !== 'shared') return
    const controller = new AbortController()
    let running = false
    const update = async () => {
      if (running) return
      running = true
      try {
        const result = await fetch(`/api/forex-signals?pair=${encodeURIComponent(pair)}`, { signal: controller.signal, cache: 'no-store' })
        if (!result.ok) throw new Error()
        const { decisions } = await result.json() as { decisions: Signal[] }
        if (!controller.signal.aborted) setFeed({ pair, rows: decisions, error: '' })
      } catch {
        if (!controller.signal.aborted) setFeed({ pair, rows: [], error: 'Shared decisions are temporarily unavailable. We’ll retry shortly.' })
      } finally { running = false }
    }
    void update()
    const timer = window.setInterval(update, 15000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [pair, source])

  const choosePair = (value: string) => { setPair(value); setFilter('All') }
  const chooseSource = (value: Source) => { if (value !== source) { setFilter('All'); setFeed(null); setSource(value) } }
  const changeView = (value: View) => { setView(value); main.current?.focus({ preventScroll: true }); window.scrollTo(0, 0) }
  const demoPair = toDemoPair(pair)
  const botEntries = connected ? (desk.state?.bot.activityLog ?? []) : []
  const rows = source === 'shared' && feed?.pair === pair ? feed.rows : []
  const error = source === 'shared' && feed?.pair === pair ? feed.error : ''
  const loading = source === 'shared' && feed?.pair !== pair
  const description: Record<View, string> = {
    Trade: 'Trading workspace',
    Markets: 'Choose a currency pair to monitor in the terminal.',
    'Knowledge Base': 'Insert forex statistics and market reading patterns for your AI bot.',
    'Strategy Chat': 'Discuss and add trading strategies before executing trades.',
    'Decision Log': connected ? 'Review and filter the decisions for your selected market.' : 'Review and filter logged bot decisions.',
    'MCP Connector': 'Verify your Exness account through MetaTrader 5 before showing it on your dashboard.',
  }
  const linkToLog = () => { setFilter('All'); changeView('Decision Log') }
  const openRecommendations = () => {
    setView('Markets')
    window.setTimeout(() => {
      document.getElementById('market-recommendations')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 50)
  }
  const selectMarket = (symbol?: string, unavailable = false) => <label className="relative inline-flex min-w-0 items-center">
    <select aria-label={unavailable ? 'Market (MCP Connector disconnected)' : 'Select market'} disabled={unavailable} value={unavailable ? '' : pair} className={`${secondary} min-w-24 max-w-full appearance-none pr-8 disabled:cursor-not-allowed disabled:hover:border-line disabled:hover:bg-[#3c3a37]`} onChange={(e) => { if (e.target.value) choosePair(e.target.value) }}>
      {unavailable ? <option value="">{'\u00a0'}</option> : myMarkets.map((option) => <option key={option.symbol} value={option.symbol}>{option.symbol === pair && symbol ? symbol : option.symbol}</option>)}
    </select>
    <span className="pointer-events-none absolute right-2.5 text-ink"><Icon name="chevron" size={14}/></span>
  </label>
  const performance = overview?.data?.performance
  const equity = account?.equity
  const formatMoney = (value: number, currency: string, digits: number) =>
    `${new Intl.NumberFormat(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value)} ${currency}`

  return <div data-workspace-theme={theme} className="min-h-screen border-t-2 border-workspace-violet bg-(--workspace-bg) font-sans text-(--workspace-ink)">
    <div className="mx-auto max-w-[1480px] px-4 sm:px-8 lg:pl-6 lg:pr-8 xl:pl-8 xl:pr-12">
      <header className="flex flex-wrap items-start justify-between gap-x-12 gap-y-3 py-4 sm:py-5">
        <div className="flex items-center gap-4">
          <span className="grid size-12 shrink-0 place-items-center rounded-xl border-2 border-current bg-(--workspace-surface)"><Icon name="logo" size={25}/></span>
          <div><p className="font-display text-3xl leading-none font-bold tracking-tight">TrAIder<span className="text-workspace-violet">.</span></p><p className="mt-1 text-sm font-medium text-(--workspace-muted)">Forex workspace</p></div>
        </div>
        <div className="ml-auto flex min-w-0 max-w-full flex-wrap items-center justify-end gap-3 sm:flex-nowrap">
          <div className="min-w-0 max-w-full text-right text-sm leading-5 wrap-break-word sm:max-w-sm">
            {displayName && <p className="font-bold">{displayName}</p>}
            {connected && account ? <>
              <div className="flex flex-wrap items-center justify-end gap-x-2 gap-y-1">
                <p className={`inline-flex items-center gap-1.5 text-xs font-semibold ${theme === 'dark' ? 'text-mint' : 'text-[#146c53]'}`}><span className={`size-2 shrink-0 rounded-full ${theme === 'dark' ? 'bg-mint' : 'bg-[#198765]'}`} aria-hidden="true"/> MCP connected · MetaTrader 5</p>
                <span className={`rounded-md border px-2 py-0.5 text-[11px] font-bold leading-tight ${account.mode === 'real'
                  ? (theme === 'dark' ? 'border-amber/30 bg-[#33291e] text-amber' : 'border-[#d6a45b] bg-[#fff4e3] text-[#855100]')
                  : (theme === 'dark' ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-[#7ec5ad] bg-[#e6f6f0] text-[#146c53]')}`}>{account.mode === 'real' ? 'REAL ACCOUNT' : 'DEMO ACCOUNT'}</span>
              </div>
              <p className="font-semibold">{account.company}</p>
              <p className="text-xs text-(--workspace-muted)">{account.server} · Account ending in {account.loginTail}</p>
            </> : <>
              {!displayName && <p className="font-bold">Trading account</p>}
              <p className="text-(--workspace-muted)">No broker connected</p>
              <p className="text-(--workspace-muted)">MetaTrader 5</p>
            </>}
          </div>
          <ProfileMenu displayName={displayName} account={account} connected={connected} openSetup={() => changeView('MCP Connector')} theme={theme} setTheme={setTheme} source={source} onSourceChange={chooseSource}/>
        </div>
      </header>
      <div className="grid min-w-0 gap-5 lg:grid-cols-[152px_minmax(0,1fr)] lg:gap-8 xl:gap-10">
        <Sidebar view={view} setView={changeView} connected={connected}/>
        <main ref={main} tabIndex={-1} className="min-w-0 pb-8 outline-none [--color-canvas:#242220] [--color-panel:var(--color-terminal)] [--color-line:var(--color-terminal-line)] [--color-muted:var(--color-terminal-muted)]">
        <section
          aria-label="Workspace status"
          className="mb-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border border-(--workspace-line) bg-(--workspace-surface) px-3.5 py-2.5 text-xs text-(--workspace-ink)"
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <span className={`size-2 shrink-0 rounded-full ${connected ? 'bg-[#198765]' : 'bg-[#b7791f]'}`} aria-hidden="true"/>
              MT5: <span className="font-mono font-normal text-(--workspace-muted)">{connected ? (account?.mode === 'real' ? 'Connected (Real)' : 'Connected (Demo)') : 'Disconnected'}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 font-semibold">
              Bridge: <span className="font-mono font-normal text-(--workspace-muted)">{connected && mt5.bridgeStatus.runningVersion ? `v${mt5.bridgeStatus.runningVersion}` : connected ? 'Checking…' : '—'}</span>
              {connected && (mt5.bridgeStatus.state === 'outdated' || mt5.bridgeStatus.state === 'legacy') && (
                <button type="button" onClick={() => changeView('MCP Connector')} className="rounded border border-[#b7791f]/40 bg-[#b7791f]/15 px-1.5 py-0.5 text-[11px] font-bold text-[#9a5c00] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-workspace-violet dark:text-amber">Update</button>
              )}
            </span>
            <span className="inline-flex items-center gap-1.5 font-semibold">
              Bot: <span className="font-mono font-normal text-(--workspace-muted)">{connected ? (desk.state?.bot.running ? 'Running' : 'Stopped') : 'Stopped'}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 font-semibold">
              Strategy: <span className="font-mono font-normal text-(--workspace-muted)">{connected && desk.state?.activeStrategyName ? desk.state.activeStrategyName : 'Trend Breakout'}</span>
            </span>
          </div>
          {!connected && (
            <button type="button" onClick={() => changeView('MCP Connector')} className="font-semibold text-workspace-violet underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-workspace-violet">
              Connect MT5 →
            </button>
          )}
        </section>
        {view === 'Trade' ? <h1 className="sr-only">Trade</h1> : <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div><h1 className="font-display text-3xl font-bold tracking-tight sm:text-4xl">{view}</h1><p className="mt-1.5 text-sm leading-relaxed text-(--workspace-muted)">{description[view]}</p></div>
          {view === 'Decision Log' && <div className="flex flex-wrap gap-2">
            <div className="[color-scheme:dark]">{selectMarket(undefined, !connected)}</div>
            <DecisionSource source={source} onChange={chooseSource}/>
          </div>}
        </div>}
        <div className="text-ink [color-scheme:dark]">
        {view === 'Trade' && <div>
          <div className="mb-3 grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(210px,29%)] lg:gap-4">
            <section className={`${panel} flex flex-col p-2.5`} aria-labelledby="chart-heading">
              <div className="flex flex-wrap items-center justify-between gap-2 px-1 pb-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2"><h2 id="chart-heading" className="font-display text-xl leading-none font-bold tracking-tight">Chart</h2>{selectMarket(mt5Market?.symbol, !connected)}</div>
                <div className="flex max-w-full flex-wrap gap-1" role="group" aria-label="Chart interval">{periods.map((option) => <button type="button" aria-pressed={period === option} key={option} onClick={() => setPeriod(option)} className={`size-11 rounded-md border font-mono text-sm font-medium ${period === option ? 'border-[#ceb3ff] bg-[#e4d3ff] text-[#352055]' : 'border-line bg-[#44423f] text-ink hover:bg-[#55514c]'}`}>{option}</button>)}</div>
              </div>
              {connected && mt5Market?.candles.length ? <div className="flex-1 rounded-xl border border-white/10 bg-[#44423f] px-3 pb-2.5"><Chart key={`${pair}-${period}`} market={mt5Market} period={period}/><p className="mt-2 flex items-center gap-1.5 text-sm text-muted"><Icon name="info" size={14}/> MT5 price bars · UTC · Refreshes every 15 seconds</p></div>
                : <div className="flex min-h-[190px] flex-1 flex-col rounded-xl border border-white/10 bg-[#44423f] p-2.5">
                  <div className="flex flex-1 flex-col items-center justify-center px-2 py-2 text-center">
                    {!connected && <span className="mb-2 grid size-8 place-items-center rounded-lg border border-white/20 bg-[#393734] text-[#e4d3ff]"><Icon name="plug" size={17}/></span>}
                    <p role="status" className="max-w-72 text-base leading-snug font-semibold">{connected ? (overview?.data ? 'No price bars for this market and interval.' : mt5Message) : 'Connect through the MCP Connector to show chart data.'}</p>
                    {!connected && <p className="mt-2 text-sm text-muted">{mt5.connection.message || 'Live market data from MetaTrader 5.'}</p>}
                  </div>
                  {!connected && <button type="button" onClick={() => changeView('MCP Connector')} className="inline-flex min-h-11 min-w-32 items-center justify-center gap-2 self-end rounded-lg bg-workspace-lavender px-4 text-sm font-bold text-workspace-on-lavender hover:bg-workspace-lavender-hover">Start <Icon name="arrow" size={16}/></button>}
                </div>}
            </section>
            <div className="flex min-w-0 flex-col gap-2.5">
              <dl className="grid grid-cols-2 gap-3">
                <AccountMetric label="Equity" value={equity ? formatMoney(equity.value, equity.currency, equity.digits) : '—'} detail={equity ? 'Current MT5 account equity' : 'Equity is unavailable. Connect using the latest MT5 bridge.'}/>
                <AccountMetric label="Total Earned" value={performance ? formatMoney(performance.earned, performance.currency, performance.digits) : '—'} detail="Net profit or loss from closed MT5 positions"/>
              </dl>
              <CurrentDecision signal={rows[0]} botEntry={botEntries[0]} source={source} openLog={linkToLog} error={loading ? 'Checking shared decisions…' : error} connected={connected}/>
            </div>
          </div>
          {connected && <PerformanceCards data={performance} message={mt5Message}/>}
        </div>}
        {view === 'Knowledge Base' && <KnowledgeBase selectedPair={(demoPair ?? 'EUR/USD') as ScopePair} availablePairs={marketSymbols} backtestResults={backtestResults}/>}
        {view === 'Strategy Chat' && <StrategyChat selectedPair={(demoPair ?? 'EUR/USD') as ScopePair} selectedPeriod={period} availablePairs={marketSymbols}/>}
        {view === 'Decision Log' && <div className="grid gap-4">
          <DecisionLog source={source} botEntries={botEntries} rows={rows} filter={filter} setFilter={setFilter} full onExpand={linkToLog} loading={loading} error={error} now={now} connected={connected}/>
          <Mt5DealsSection connected={connected} account={account} state={desk.state}/>
        </div>}
        {view === 'Markets' && <div className="grid gap-4">
          <MarketSearchBar
            connected={connected}
            myMarkets={myMarkets}
            activeBotSymbol={activeBotSymbol}
            recommendations={desk.recs?.markets}
            backtestResults={backtestResults}
            backtestBusy={backtestJob.status === 'running'}
            switchGuards={switchGuards}
            listMt5Markets={mt5.listMt5Markets}
            onAddMarket={addMarket}
            onRequestSwitch={setSwitchRequest}
            onRunBacktest={(sym) => { setBacktestQueue([]); void runSingleBacktest(sym) }}
          />
          <MarketRecommendationPanel
            connected={connected}
            account={account}
            desk={desk}
            switchGuards={switchGuards}
            switchNotice={switchNotice}
            onRequestSwitch={setSwitchRequest}
          />
          <MyMarketsSection
            connected={connected}
            myMarkets={myMarkets}
            selectedSymbol={pair}
            activeBotSymbol={activeBotSymbol}
            openPositionSymbols={openPositionSymbols}
            unavailableSymbols={unavailableSymbols}
            recommendations={desk.recs?.markets}
            backtestJob={backtestJob}
            backtestQueue={backtestQueueState}
            backtestSummary={backtestSummary}
            backtestResults={backtestResults}
            backtestResearchResults={backtestResearchResults}
            backtestQueueRemaining={backtestQueue.length}
            backtestNotice={backtestNotice}
            researchEquityInput={researchEquityInput}
            onResearchEquityChange={setResearchEquityInput}
            switchGuards={switchGuards}
            onRemoveMarket={removeMarket}
            onOpenOnTrade={(sym) => { choosePair(sym); changeView('Trade') }}
            onRequestSwitch={setSwitchRequest}
            onRunBacktest={(sym) => { setBacktestQueue([]); void runSingleBacktest(sym) }}
            onRunBacktestAll={runBacktestAll}
            onRunBacktestAllBroker={() => void runBacktestAllBroker()}
            onPauseQueue={() => void handlePauseQueue()}
            onResumeQueue={() => void handleResumeQueue()}
            onCancelBacktest={() => void handleCancelBacktest()}
            onCompareResult={(res) => setCompareResult(res)}
          />
          <BacktestComparisonDialog
            result={compareResult}
            activeStrategyId={desk.state?.activeStrategy}
            switchGuards={switchGuards}
            busy={strategyBusy}
            onUseStrategy={(sym, sid) => void handleUseStrategy(sym, sid)}
            onClose={() => setCompareResult(null)}
          />
          <MarketSwitchConfirmDialog
            request={switchRequest}
            busy={switchBusy}
            onConfirm={() => void confirmSwitchMarket()}
            onCancel={() => setSwitchRequest(null)}
          />
        </div>}
        {view === 'MCP Connector' && <>
          <Mt5Setup {...mt5}/>
          <details className={`${panel} mt-4 p-4`}>
            <summary className="min-h-11 cursor-pointer pt-2.5 text-sm font-semibold text-violet">Generic MCP server · Share Pipline decisions</summary>
            <GenericConnector/>
          </details>
        </>}
        <div hidden={view !== 'Trade'}><DemoTradingDesk connected={connected} pair={pair} account={account} desk={desk} placeDemoOrder={mt5.placeDemoOrder} closeDemoPosition={mt5.closeDemoPosition} setDemoOrdersBlocked={mt5.setDemoOrdersBlocked} startDemoBot={mt5.startDemoBot} stopDemoBot={mt5.stopDemoBot} resetDrawdownHalt={mt5.resetDrawdownHalt} openRecommendations={openRecommendations}/></div>
        </div>
        <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-(--workspace-line) pt-3 text-sm text-(--workspace-muted)"><span className="inline-flex items-center gap-2"><Icon name="shield" size={16}/> Real accounts are read-only · Demo orders require --allow-demo-trading</span><span className="inline-flex items-center gap-2"><Icon name="clock" size={15}/> {now ? utcTime(now) : '—'} UTC</span></footer>
        </main>
      </div>
    </div>
  </div>
}
