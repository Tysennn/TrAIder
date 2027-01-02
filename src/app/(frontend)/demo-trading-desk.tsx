'use client'

import { useCallback, useEffect, useState } from 'react'
import type { DemoActionResult, DemoTradingState, MarketRecommendations, Mt5Money } from './mt5'
import { UseMarketButton, type MarketSwitchGuards, type SwitchMarketRequest } from './use-market'

type Side = 'Buy' | 'Sell'
type PendingConfirm =
  | { kind: 'order'; side: Side }
  | { kind: 'close'; ticket: number; symbol: string; side: Side; volume: number }
  | null

const forexSymbols = new Set(['EURUSDm', 'GBPUSDm', 'AUDUSDm', 'USDCADm', 'USDJPYm'])
const card = 'rounded-xl border border-line bg-panel p-3.5 sm:p-4'
const control = 'min-h-11 rounded-lg border border-line bg-[#3c3a37] px-3 text-sm font-semibold text-ink hover:bg-[#494642] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'
const positive = 'min-h-11 rounded-lg border border-[#397760] bg-[#225b46] px-3 text-sm font-semibold text-white enabled:hover:bg-[#2c6b54] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'
const danger = 'min-h-11 rounded-lg border border-[#ad6863] bg-[#813d38] px-3 text-sm font-semibold text-white enabled:hover:bg-[#944944] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'

function formatAmount(amount?: Mt5Money) {
  if (!amount) return '—'
  const value = new Intl.NumberFormat(undefined, { minimumFractionDigits: amount.digits, maximumFractionDigits: amount.digits }).format(amount.value)
  return `${value} ${amount.currency}`
}

function formatSignedMoney(value: number, currency: string, digits: number) {
  const formatted = new Intl.NumberFormat(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value)
  return `${value > 0 ? '+' : ''}${formatted} ${currency}`
}

function formatLogTime(unixSeconds: number | null | undefined) {
  if (!unixSeconds) return '—'
  return new Date(unixSeconds * 1000).toISOString().slice(11, 19)
}

function formatCountdown(nextCandleTime: number | null | undefined, nowMs: number): string {
  if (!nextCandleTime) return '—'
  const remaining = Math.max(0, Math.floor(nextCandleTime - nowMs / 1000))
  const minutes = Math.floor(remaining / 60)
  const seconds = remaining % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

function formatDayTradeCloseInfo(nowMs: number): { localLabel: string; countdown: string } {
  const now = new Date(nowMs)
  const target = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), 17, 0, 0, 0))
  if (target.getTime() <= nowMs) {
    target.setUTCDate(target.getUTCDate() + 1)
  }
  const localLabel = target.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  const totalSec = Math.max(0, Math.floor((target.getTime() - nowMs) / 1000))
  const hh = Math.floor(totalSec / 3600)
  const mm = Math.floor((totalSec % 3600) / 60)
  const ss = totalSec % 60
  const countdown = `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`
  return { localLabel, countdown }
}

function makeRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

export function useDemoDeskData(
  connected: boolean,
  readDemoState: (signal: AbortSignal) => Promise<DemoTradingState>,
  getMarketRecommendations: (symbols?: string[], signal?: AbortSignal) => Promise<MarketRecommendations>,
  recommendationSymbols?: string[],
) {
  const [state, setState] = useState<DemoTradingState | null>(null)
  const [recs, setRecs] = useState<MarketRecommendations | null>(null)
  const [recsLoading, setRecsLoading] = useState(false)
  const [recsError, setRecsError] = useState('')
  const [updating, setUpdating] = useState(false)
  const [staleError, setStaleError] = useState('')
  const symbolsKey = (recommendationSymbols ?? []).slice(0, 20).join(',')

  const refresh = useCallback(async (signal: AbortSignal) => {
    setUpdating(true)
    try {
      const next = await readDemoState(signal)
      if (!signal.aborted) {
        setState(next)
        setStaleError('')
      }
    } catch (error) {
      if (!signal.aborted) {
        setStaleError(error instanceof Error ? error.message : 'Unable to refresh MT5 demo state.')
      }
    } finally {
      if (!signal.aborted) setUpdating(false)
    }
  }, [readDemoState])

  const refreshRecs = useCallback(async (signal?: AbortSignal) => {
    setRecsLoading(true)
    try {
      const list = symbolsKey ? symbolsKey.split(',').filter(Boolean).slice(0, 20) : undefined
      const next = await getMarketRecommendations(list, signal)
      if (!signal?.aborted) {
        setRecs(next)
        setRecsError('')
      }
    } catch (error) {
      if (!signal?.aborted) {
        setRecsError(error instanceof Error ? error.message : 'Unable to scan markets.')
      }
    } finally {
      if (!signal?.aborted) setRecsLoading(false)
    }
  }, [getMarketRecommendations, symbolsKey])

  useEffect(() => {
    if (!connected) {
      setState(null)
      setRecs(null)
      setRecsError('')
      setStaleError('')
      setUpdating(false)
      setRecsLoading(false)
      return
    }
    const controller = new AbortController()
    void refreshRecs(controller.signal)
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      await refresh(controller.signal)
      if (!controller.signal.aborted) {
        timer = setTimeout(() => void poll(), 4000)
      }
    }
    void poll()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [connected, refresh, refreshRecs])

  return { state, recs, recsLoading, recsError, updating, staleError, refresh, refreshRecs }
}

export type DemoDeskData = ReturnType<typeof useDemoDeskData>

export function MarketRecommendationPanel({
  connected,
  account,
  desk,
  switchGuards,
  switchNotice,
  onRequestSwitch,
}: {
  connected: boolean
  account?: { mode: 'demo' | 'real'; equity?: Mt5Money; balance?: Mt5Money }
  desk: DemoDeskData
  switchGuards: MarketSwitchGuards
  switchNotice?: string
  onRequestSwitch: (req: SwitchMarketRequest) => void
}) {
  const { state, recs, recsLoading, recsError, refreshRecs } = desk
  const currency = state?.earnings.currency ?? account?.equity?.currency ?? 'USD'

  return <section id="market-recommendations" className={`${card} scroll-mt-6`} aria-labelledby="demo-recs-title">
    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 id="demo-recs-title" className="text-base font-semibold">Market recommendation</h2>
        <p className="text-xs text-muted">Read-only scan ranked by lowest spread % of 1.5 × H1 ATR stop (max 10%, within 1% equity risk, no news block).</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {connected && recs && <span className={`rounded-md border px-2 py-0.5 text-xs font-bold ${recs.recommended.length ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-amber/30 bg-[#32281f] text-amber'}`}>{recs.summary}</span>}
        <button type="button" className={`${control} min-h-9 px-3 text-xs`} disabled={!connected || recsLoading} onClick={() => void refreshRecs()}>{recsLoading ? 'Scanning…' : 'Refresh scan'}</button>
      </div>
    </div>
    {recsError && <p role="alert" className="mb-2 rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">{recsError}</p>}
    {switchNotice && <p role="status" className="mb-2 rounded-lg border border-line bg-[#241d34] px-3 py-2 text-xs text-ink">{switchNotice}</p>}
    <div className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="Market recommendation table">
      <table className="w-full min-w-[44rem] text-left text-sm tabular-nums">
        <thead className="border-b border-line text-muted">
          <tr>{['Symbol', 'Status', 'Spread / stop', 'Min lot risk', 'News', 'Action'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{heading}</th>)}</tr>
        </thead>
        <tbody>
          {(!connected || !recs?.markets.length) && <tr><td colSpan={6} className="py-3 text-muted">{connected ? (recsLoading ? 'Scanning offered MT5 markets…' : 'No supported markets found from broker.') : 'Connect MT5 to scan markets.'}</td></tr>}
          {connected && recs?.markets.map((m) => {
            const warnings = [
              ...m.reasons,
              ...(!m.backtested ? ['Not backtested — the bot cannot start on it (manual demo orders remain allowed within limits).'] : []),
            ]
            return <tr key={m.symbol} className="border-b border-line last:border-0">
              <td className="py-2 pr-3 font-semibold whitespace-nowrap">
                {m.symbol}
                {m.active && <span className="ml-1.5 rounded bg-[#1a2d29] px-1.5 py-0.5 text-[10px] font-bold text-mint">ACTIVE</span>}
                {!m.backtested && <span className="ml-1.5 rounded bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">Not backtested</span>}
              </td>
              <td className="py-2 pr-3 text-xs">
                {m.qualifies
                  ? <span className="font-semibold text-mint">Qualified</span>
                  : <span className="text-muted">{m.reasons.join(' ')}</span>}
              </td>
              <td className="py-2 pr-3 font-mono text-xs">{m.spreadPctOfStop !== null ? `${m.spreadPctOfStop.toFixed(2)}% (${m.spreadPoints} pts)` : '—'}</td>
              <td className={`py-2 pr-3 font-mono text-xs ${m.withinRisk ? 'text-ink' : 'text-rose'}`}>{m.minLotRisk !== null ? `${m.minLotRisk.toFixed(2)} / ${m.maxRisk.toFixed(2)} ${currency}` : '—'}</td>
              <td className={`py-2 pr-3 text-xs ${m.newsAllowed ? 'text-mint' : 'text-amber'}`}>{m.newsAllowed ? 'Clear' : 'Blocked'}</td>
              <td className="py-2 text-right whitespace-nowrap">
                <UseMarketButton
                  symbol={m.symbol}
                  active={m.active}
                  guards={switchGuards}
                  onRequest={() => onRequestSwitch({
                    symbol: m.symbol,
                    backtested: m.backtested,
                    open: m.open,
                    recommended: m.qualifies,
                    warnings,
                  })}
                />
              </td>
            </tr>
          })}
        </tbody>
      </table>
    </div>
    {connected && recs && recs.skippedUnoffered.length > 0 && <p className="mt-2 text-xs text-muted">Skipped (not offered by broker): {recs.skippedUnoffered.join(', ')}</p>}
  </section>
}

export function Mt5DealsSection({
  connected,
  account,
  state,
}: {
  connected: boolean
  account?: { mode: 'demo' | 'real'; equity?: Mt5Money; balance?: Mt5Money }
  state: DemoTradingState | null
}) {
  const currency = state?.earnings.currency ?? account?.equity?.currency ?? 'USD'
  const digits = state?.earnings.digits ?? account?.equity?.digits ?? 2
  const rows = connected ? (state?.decisionLog ?? []) : []

  return <section className={card} aria-labelledby="mt5-deals-title">
    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 id="mt5-deals-title" className="text-base font-semibold">MT5 deals <span className="ml-1 text-muted">({rows.length})</span></h2>
        <p className="text-xs text-muted">Real deal history read directly from MetaTrader 5, separate from simulated and shared decisions.</p>
      </div>
      <span className="rounded-md border border-[#d4c1f6] bg-[#eae0fc] px-2 py-0.5 text-xs font-bold text-[#392066]">MT5 DEALS</span>
    </div>
    <div className="max-h-72 min-h-[6rem] overflow-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="MT5 deals table">
      <table className="w-full min-w-[34rem] text-left text-sm tabular-nums">
        <thead className="sticky top-0 border-b border-line bg-panel text-muted">
          <tr>{['Time (UTC)', 'Event', 'Symbol', 'Side', 'Price', 'Result'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{heading}</th>)}</tr>
        </thead>
        <tbody>
          {!rows.length && <tr><td colSpan={6} className="py-3 text-muted">{connected ? 'No MT5 trade deals found yet.' : 'Connect MT5 to view deal history.'}</td></tr>}
          {rows.map((entry) => {
            const pnl = entry.profit
            const resultClass = pnl === null ? 'text-muted' : pnl < 0 ? 'text-rose' : pnl > 0 ? 'text-mint' : 'text-ink'
            return <tr key={entry.ticket} className="border-b border-line last:border-0">
              <td className="py-2 pr-3 font-mono text-muted">{formatLogTime(entry.time)}</td>
              <td className="py-2 pr-3">{entry.event}</td>
              <td className="py-2 pr-3">{entry.symbol}</td>
              <td className="py-2 pr-3">{entry.side}</td>
              <td className="py-2 pr-3 font-mono">{entry.price.toFixed(5)}</td>
              <td className={`py-2 text-right font-semibold ${resultClass}`}>{pnl === null ? `${entry.volume.toFixed(2)} lot` : formatSignedMoney(pnl, currency, digits)}</td>
            </tr>
          })}
        </tbody>
      </table>
    </div>
  </section>
}

export default function DemoTradingDesk({
  connected,
  pair,
  account,
  desk,
  placeDemoOrder,
  closeDemoPosition,
  setDemoOrdersBlocked,
  startDemoBot,
  stopDemoBot,
  resetDrawdownHalt,
  openRecommendations,
}: {
  connected: boolean
  pair: string
  account?: { mode: 'demo' | 'real'; equity?: Mt5Money; balance?: Mt5Money }
  desk: DemoDeskData
  placeDemoOrder: (side: Side, requestId: string) => Promise<DemoActionResult>
  closeDemoPosition: (ticket: number, requestId: string) => Promise<DemoActionResult>
  setDemoOrdersBlocked: (blocked: boolean) => Promise<DemoActionResult>
  startDemoBot: () => Promise<DemoActionResult>
  stopDemoBot: () => Promise<DemoActionResult>
  resetDrawdownHalt: () => Promise<DemoActionResult>
  openRecommendations: () => void
}) {
  const { state, recs, recsLoading, updating, staleError, refresh } = desk
  const [notice, setNotice] = useState('Connect and verify an MT5 Demo account to view live positions and bridge bot controls.')
  const [busyAction, setBusyAction] = useState(false)
  const [confirming, setConfirming] = useState<PendingConfirm>(null)
  const [nowMs, setNowMs] = useState(0)

  useEffect(() => {
    setNowMs(Date.now())
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    if (!connected) setConfirming(null)
  }, [connected])

  const isDemo = (state?.mode ?? account?.mode) === 'demo'
  const tradingEnabled = Boolean(connected && isDemo && state?.tradingEnabled)
  const blocked = Boolean(state?.blocked)
  const botRunning = Boolean(connected && state?.bot.running)
  const botOpenCount = state?.botOpenPositions ?? 0
  const maxOpen = state?.limits.maxOpenPositions ?? 1
  const tradesToday = state?.tradesToday ?? 0
  const maxTrades = state?.limits.maxTradesPerDay ?? 2
  const dailyLossPct = state?.dailyLossPct ?? 0
  const maxDailyLossPct = state?.limits.maxDailyLossPct ?? 3
  const peakDrawdownPct = state?.peakDrawdownPct ?? 0
  const maxPeakDrawdownPct = state?.limits.maxPeakDrawdownPct ?? 10
  const haltedByDrawdown = Boolean(state?.haltedByDrawdown)
  const calcLot = state?.risk.calculatedLot ?? 0
  const moneyAtRisk = state?.risk.moneyAtRisk ?? 0
  const riskSkipReason = state?.risk.skipReason ?? null
  const newsAllowed = state?.risk.newsAllowed ?? false
  const newsStatus = state?.risk.newsStatus ?? 'News data unavailable.'

  async function handleResetDrawdownHalt() {
    setBusyAction(true)
    try {
      const res = await resetDrawdownHalt()
      setNotice(res.status === 'ok'
        ? 'Peak drawdown halt cleared. Peak equity reset to current equity.'
        : res.message || `Unable to reset drawdown halt (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Failed to reset drawdown halt.')
    } finally {
      setBusyAction(false)
    }
  }

  async function handleStartBot() {
    setBusyAction(true)
    try {
      const res = await startDemoBot()
      setNotice(res.status === 'ok'
        ? 'Bridge bot started. It runs inside the bridge even if you close this tab.'
        : res.message || `Unable to start bot (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Failed to start bot.')
    } finally {
      setBusyAction(false)
    }
  }

  async function handleStopBot() {
    setBusyAction(true)
    try {
      const res = await stopDemoBot()
      setNotice(res.status === 'ok'
        ? 'Bridge bot stopped.'
        : res.message || `Unable to stop bot (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Failed to stop bot.')
    } finally {
      setBusyAction(false)
    }
  }

  async function executeOrder(side: Side) {
    setConfirming(null)
    setBusyAction(true)
    try {
      const res = await placeDemoOrder(side, makeRequestId())
      setNotice(res.status === 'ok'
        ? `Demo ${side} order executed in MT5${res.order ? ` (order #${res.order})` : ''}.`
        : res.message || `Order refused (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Order request failed.')
    } finally {
      setBusyAction(false)
    }
  }

  async function executeClose(ticket: number) {
    setConfirming(null)
    setBusyAction(true)
    try {
      const res = await closeDemoPosition(ticket, makeRequestId())
      setNotice(res.status === 'ok'
        ? `Position #${ticket} closed in MT5.`
        : res.message || `Close refused (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Close request failed.')
    } finally {
      setBusyAction(false)
    }
  }

  async function toggleBlocked(nextBlocked: boolean) {
    setBusyAction(true)
    try {
      const res = await setDemoOrdersBlocked(nextBlocked)
      setNotice(res.status === 'ok'
        ? (nextBlocked ? 'New demo orders are blocked on the bridge. Closing opposite bot positions is still allowed.' : 'New demo orders are allowed again on the bridge.')
        : res.message || `Unable to update block setting (${res.status}).`)
      await refresh(AbortSignal.timeout(10000))
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Failed to update block setting.')
    } finally {
      setBusyAction(false)
    }
  }

  const quote = connected ? state?.quote : null
  const currency = state?.earnings.currency ?? account?.equity?.currency ?? 'USD'
  const digits = state?.earnings.digits ?? account?.equity?.digits ?? 2
  const statusBadge = connected && staleError && state
    ? 'Stale'
    : connected && updating
      ? 'Updating…'
      : null

  const stats = [
    ['quote', connected ? `${state?.symbol ?? pair} bid / ask` : 'Market bid / ask', quote ? `${quote.bid.toFixed(quote.digits)} / ${quote.ask.toFixed(quote.digits)}` : '—'],
    ['equity', isDemo ? 'Demo equity' : 'Account equity', connected ? formatAmount(state?.equity ?? account?.equity) : '—'],
    ['balance', isDemo ? 'Demo balance' : 'Account balance', connected ? formatAmount(state?.balance ?? account?.balance) : '—'],
    ['bot', 'Bridge bot', connected ? (botRunning ? 'Running' : 'Stopped') : 'Stopped'],
  ]

  const earningsCards = [
    ['Closed profit or loss', 'Whole account · incl. commission, swap, fees', state?.earnings.closedAccount],
    ['This bot', `Magic ${state?.magic ?? '—'} only · net closed P/L`, state?.earnings.closedBot],
    ['Open profit or loss', 'Live floating P/L + swap', state?.earnings.openTotal],
  ] as const

  const canPlaceOrder = tradingEnabled && !blocked && !haltedByDrawdown && !busyAction
    && calcLot > 0 && newsAllowed
    && botOpenCount < maxOpen && tradesToday < maxTrades && dailyLossPct < maxDailyLossPct
  const lastCandleText = connected && state?.bot.lastCandleTime ? `${formatLogTime(state.bot.lastCandleTime)} UTC` : '—'
  const nextCountdown = connected && botRunning && nowMs ? formatCountdown(state?.bot.nextCandleTime, nowMs) : '—'
  const activityLog = connected ? (state?.bot.activityLog ?? []) : []

  // Market-not-active notice derived strictly from bridge scan data (never while loading).
  const activeMarketStatus = connected && !recsLoading && state && recs
    ? recs.markets.find((m) => m.symbol === state.symbol) ?? null
    : null
  const inactiveReasons: string[] = []
  if (activeMarketStatus) {
    if (!activeMarketStatus.open) inactiveReasons.push('market is closed')
    if (!activeMarketStatus.quoteFresh) inactiveReasons.push('quote is stale or unavailable')
    if (!activeMarketStatus.h1Fresh) inactiveReasons.push('H1 candles are stale')
    if (!activeMarketStatus.h4Fresh) inactiveReasons.push('H4 candles are stale')
  }
  const offeredForex = recs?.markets.filter((m) => forexSymbols.has(m.symbol)) ?? []
  const allForexClosed = Boolean(offeredForex.length > 0 && offeredForex.every((m) => !m.open))
  const noneQualify = Boolean(recs && recs.recommended.length === 0)

  return <section aria-labelledby="demo-desk-title" className="mt-5 grid gap-3">
    <header className="flex flex-wrap items-center justify-between gap-2 text-(--workspace-ink)">
      <div>
        <h2 id="demo-desk-title" className="font-display text-2xl font-bold tracking-tight">Demo Trading Desk</h2>
        <p className="text-sm text-(--workspace-muted)">Live MT5 data when connected. Real orders run only on verified MT5 DEMO accounts with <code className="font-mono">--allow-demo-trading</code>.</p>
      </div>
      <div className="flex items-center gap-2">
        {statusBadge && <span role="status" className={`rounded-md border px-2 py-1 text-xs font-semibold ${statusBadge === 'Stale' ? 'border-amber/30 bg-[#32281f] text-amber' : 'border-line bg-[#3c3a37] text-muted'}`}>{statusBadge}</span>}
        <span className="rounded-md border border-[#d4c1f6] bg-[#eae0fc] px-2 py-1 text-xs font-bold text-[#392066]">DEMO ONLY</span>
      </div>
    </header>

    {connected && !isDemo && <p role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm text-amber">You are connected to a REAL account. Order execution is permanently disabled and cannot be overridden.</p>}
    {connected && isDemo && state && !state.tradingEnabled && <p role="status" className="rounded-lg border border-line bg-[#241d34] p-3 text-sm text-muted">Bridge is running in read-only mode. Restart it with <code className="font-mono text-ink">--allow-demo-trading</code> and approve this browser again to enable demo trading.</p>}
    {connected && haltedByDrawdown && <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose/40 bg-[#33222d] p-3 text-sm text-rose">
      <span>10% peak drawdown halt is active ({peakDrawdownPct.toFixed(2)}% from peak). Bot stopped and new orders blocked until manually reset.</span>
      <button type="button" className={control} disabled={busyAction} onClick={() => void handleResetDrawdownHalt()}>Reset drawdown halt</button>
    </div>}
    {inactiveReasons.length > 0 && activeMarketStatus && <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm text-amber">
      <div className="min-w-0">
        <p className="font-semibold">{activeMarketStatus.symbol} is not active: {inactiveReasons.join(', ')}.</p>
        <p className="mt-0.5 text-xs text-amber/90">
          {allForexClosed && 'All forex pairs are closed. '}
          {noneQualify ? 'Do not trade now.' : `Next qualified market available: ${recs?.recommended[0]?.symbol}.`}
        </p>
      </div>
      <button type="button" className={control} onClick={openRecommendations}>See recommended markets</button>
    </div>}
    {connected && state?.bot.lastError && <p role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm text-amber">{state.bot.lastError}</p>}
    {connected && staleError && <p role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm text-amber">{staleError}</p>}

    <dl className={`${card} grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-[1.45fr_1fr_1fr_1fr]`}>
      {stats.map(([key, label, value]) => <div className="min-w-0" key={key}><dt className="text-sm text-muted">{label}</dt><dd className={`mt-1 min-h-5 font-mono text-sm font-semibold tabular-nums wrap-anywhere sm:min-h-6 sm:text-base ${key === 'bot' && botRunning ? 'text-mint' : ''}`}>{value}</dd></div>)}
    </dl>

    <div className="grid gap-3 sm:grid-cols-3">
      {earningsCards.map(([label, detail, value]) => {
        const display = connected && value !== undefined ? formatSignedMoney(value, currency, digits) : '—'
        const tone = value === undefined || !connected ? 'text-muted' : value < 0 ? 'text-rose' : value > 0 ? 'text-mint' : 'text-ink'
        return <div key={label} className={card}>
          <p className="text-sm font-semibold text-muted">{label}</p>
          <p className={`mt-1 font-mono text-lg font-bold tabular-nums wrap-anywhere ${tone}`}>{display}</p>
          <p className="mt-1 text-xs text-muted">{detail}</p>
        </div>
      })}
    </div>

    <div className={`${card} grid gap-4`}>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {nowMs > 0 && (() => {
          const { localLabel, countdown } = formatDayTradeCloseInfo(nowMs)
          return <span className="w-full font-semibold text-ink">Day trading: positions close at {localLabel} <span className="font-mono font-normal text-muted">(in {countdown})</span></span>
        })()}
        <span>Status: <strong className={botRunning ? 'text-mint' : 'text-ink'}>{botRunning ? 'Running' : 'Stopped'}</strong></span>
        <span>Last candle: <strong className="font-mono text-ink">{lastCandleText}</strong></span>
        <span>Next candle in: <strong className="font-mono text-ink">{nextCountdown}</strong></span>
        <span>Symbol: <strong className="text-ink">{state?.symbol ?? 'EURUSDm'}</strong>{connected && state && !state.backtested && <span className="ml-1.5 rounded bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">Not backtested</span>}</span>
        <span>Strategy: <strong className="text-ink">{state?.activeStrategyName ?? 'Trend Breakout'}</strong>{connected && state?.demoTrial?.active && <span className="ml-1.5 rounded border border-amber/35 bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">Demo trial · {state.demoTrial.trades ?? 0} trades · {formatSignedMoney(state.demoTrial.netResult ?? 0, currency, digits)}</span>}</span>
        <span>Calculated lot: <strong className="font-mono text-ink">{calcLot > 0 ? calcLot.toFixed(2) : 'Skipped'}</strong></span>
        <span>Money at risk: <strong className="font-mono text-ink">{moneyAtRisk > 0 ? `${moneyAtRisk.toFixed(2)} ${currency}` : '—'}</strong></span>
        <span>Bot open: <strong className="text-ink">{botOpenCount}/{maxOpen}</strong></span>
        <span>Today: <strong className="text-ink">{tradesToday}/{maxTrades} trades</strong></span>
        <span>Daily loss: <strong className={dailyLossPct >= maxDailyLossPct ? 'text-rose' : 'text-ink'}>{dailyLossPct.toFixed(2)}%/{maxDailyLossPct}%</strong></span>
        <span>Peak DD: <strong className={peakDrawdownPct >= maxPeakDrawdownPct || haltedByDrawdown ? 'text-rose' : 'text-ink'}>{peakDrawdownPct.toFixed(2)}%/{maxPeakDrawdownPct}%</strong></span>
      </div>
      {connected && (riskSkipReason || !newsAllowed) && <p role="status" className="rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">{riskSkipReason || newsStatus}</p>}
      <fieldset disabled={!connected || busyAction}>
        <legend className="mb-2 text-sm font-semibold text-muted">Bridge bot · H4 EMA 50/200 + H1 20-bar Breakout</legend>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={positive} disabled={botRunning || !tradingEnabled || haltedByDrawdown || (state !== null && !state.backtested)} onClick={() => void handleStartBot()}>Start bot</button>
          <button type="button" className={control} disabled={!botRunning} onClick={() => void handleStopBot()}>Stop bot</button>
          <button type="button" className={danger} disabled={!connected || !isDemo || blocked} onClick={() => void toggleBlocked(true)}>Block all new orders</button>
          <button type="button" className={control} disabled={!connected || !isDemo || !blocked} onClick={() => void toggleBlocked(false)}>Allow orders again</button>
        </div>
        <p className="mt-2 text-xs text-muted">Runs inside the bridge process and keeps running if you close this tab. New entries allowed 08:00–16:00 UTC. Every bot position closes at 17:00 UTC (even if new orders are blocked, limits are reached, or the strategy changed). Stops automatically on bridge restart or 10% peak drawdown.</p>
      </fieldset>
      <fieldset disabled={!connected || busyAction}>
        <legend className="mb-2 text-sm font-semibold text-muted">Manual demo order · {calcLot > 0 ? `${calcLot.toFixed(2)} lot` : 'sizing skipped'} ({state?.symbol ?? 'EURUSDm'})</legend>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={positive} disabled={!canPlaceOrder} onClick={() => setConfirming({ kind: 'order', side: 'Buy' })}>Buy</button>
          <button type="button" className={danger} disabled={!canPlaceOrder} onClick={() => setConfirming({ kind: 'order', side: 'Sell' })}>Sell</button>
          {connected && <span className={`text-sm font-semibold ${blocked || haltedByDrawdown || !newsAllowed || riskSkipReason ? 'text-amber' : 'text-muted'}`}>{!isDemo ? 'Real account (disabled)' : !state?.tradingEnabled ? 'Bridge read-only' : haltedByDrawdown ? 'Halted (10% peak DD)' : blocked ? 'Orders blocked on bridge' : !newsAllowed ? 'News filter paused' : riskSkipReason ? 'Skipped (risk > 1%)' : botOpenCount >= maxOpen ? 'Open position limit reached' : tradesToday >= maxTrades ? 'Daily trade limit reached' : dailyLossPct >= maxDailyLossPct ? 'Daily loss limit reached' : 'Ready for demo orders'}</span>}
        </div>
      </fieldset>

      {confirming && <div role="alertdialog" aria-label="Confirm demo order action" className="rounded-lg border border-violet/40 bg-[#241d34] p-3.5">
        <p className="text-sm font-semibold text-ink">
          {confirming.kind === 'order'
            ? `Place a real MT5 DEMO ${confirming.side} order on ${state?.symbol ?? 'EURUSDm'} (${calcLot.toFixed(2)} lot, est. risk ${moneyAtRisk.toFixed(2)} ${currency}) with ATR stop-loss and 2R take-profit?`
            : `Close MT5 DEMO position #${confirming.ticket} (${confirming.symbol} ${confirming.side} ${confirming.volume.toFixed(2)} lot)?`}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            className={confirming.kind === 'order' && confirming.side === 'Buy' ? positive : danger}
            disabled={busyAction}
            onClick={() => confirming.kind === 'order' ? void executeOrder(confirming.side) : void executeClose(confirming.ticket)}
          >
            {busyAction ? 'Sending…' : confirming.kind === 'order' ? `Confirm ${confirming.side}` : 'Confirm Close'}
          </button>
          <button type="button" className={control} disabled={busyAction} onClick={() => setConfirming(null)}>Cancel</button>
        </div>
      </div>}

      <p role="status" className="border-t border-line pt-2.5 text-sm text-muted">{connected ? notice : 'Connect and verify your MT5 Demo account in MCP Connector to enable live demo controls.'}</p>
    </div>

    <section className={card} aria-labelledby="demo-positions-title">
      <h3 id="demo-positions-title" className="mb-2 text-sm font-semibold">Open positions <span className="ml-1 text-muted">({connected ? (state?.positions.length ?? 0) : 0})</span></h3>
      <div className="min-h-[8.5rem] overflow-x-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="MT5 open positions table">
        <table className="w-full min-w-[38rem] text-left text-sm tabular-nums">
          <thead className="border-b border-line text-muted">
            <tr>{['Ticket', 'Symbol', 'Side', 'Lots', 'Open', 'SL / TP', 'Profit', 'Action'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{heading}</th>)}</tr>
          </thead>
          <tbody>
            {(!connected || !state?.positions.length) && <tr><td colSpan={8} className="py-3 text-muted">{connected ? 'No open positions in MT5.' : 'Connect MT5 to load open positions.'}</td></tr>}
            {connected && state?.positions.map((pos) => {
              const net = pos.profit + pos.swap
              return <tr key={pos.ticket} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 font-mono text-muted">#{pos.ticket}</td>
                <td className="py-2 pr-3">{pos.symbol}{pos.managed && <span className="ml-1.5 rounded bg-[#29213d] px-1.5 py-0.5 text-[10px] font-bold text-violet">BOT</span>}</td>
                <td className="py-2 pr-3">{pos.side}</td>
                <td className="py-2 pr-3">{pos.volume.toFixed(2)}</td>
                <td className="py-2 pr-3 font-mono">{pos.openPrice.toFixed(5)}</td>
                <td className="py-2 pr-3 font-mono text-xs text-muted">{pos.sl ? pos.sl.toFixed(5) : '—'} / {pos.tp ? pos.tp.toFixed(5) : '—'}</td>
                <td className={`py-2 pr-3 font-semibold ${net < 0 ? 'text-rose' : net > 0 ? 'text-mint' : 'text-ink'}`}>{formatSignedMoney(net, currency, digits)}</td>
                <td className="py-2 text-right">
                  {pos.managed
                    ? <button type="button" className={`${control} min-h-9 px-2.5 text-xs`} disabled={!tradingEnabled || busyAction} onClick={() => setConfirming({ kind: 'close', ticket: pos.ticket, symbol: pos.symbol, side: pos.side, volume: pos.volume })}>Close</button>
                    : <span className="text-xs text-muted">External</span>}
                </td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
    </section>

    <section className={card} aria-labelledby="demo-bot-log-title">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 id="demo-bot-log-title" className="text-sm font-semibold">Bot activity log <span className="ml-1 text-muted">({activityLog.length})</span></h3>
        <span className="rounded-md border border-violet/25 bg-[#29213d] px-2 py-0.5 text-xs font-bold text-violet">H4/H1</span>
      </div>
      <div className="max-h-56 min-h-[5rem] overflow-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="Bridge bot activity log">
        <table className="w-full min-w-[32rem] text-left text-sm tabular-nums">
          <thead className="sticky top-0 border-b border-line bg-panel text-muted">
            <tr>{['Time (UTC)', 'Event', 'Reason'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0">{heading}</th>)}</tr>
          </thead>
          <tbody>
            {!activityLog.length && <tr><td colSpan={3} className="py-3 text-muted">{connected ? 'No bot activity yet. Start the bot to evaluate closed H1 candles.' : 'Connect MT5 to view bot activity.'}</td></tr>}
            {activityLog.map((entry) => {
              const eventClass = entry.level === 'error' ? 'text-rose' : entry.level === 'warn' ? 'text-amber' : 'text-ink'
              return <tr key={entry.id} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 font-mono text-muted">{formatLogTime(entry.time)}</td>
                <td className={`py-2 pr-3 font-semibold whitespace-nowrap ${eventClass}`}>{entry.event}</td>
                <td className="py-2 text-muted">{entry.reason}</td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
    </section>
  </section>
}
