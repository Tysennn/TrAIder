'use client'

import { useEffect, useRef, useState } from 'react'
import type { BacktestJob, BacktestQueue, BacktestResult, BacktestSegmentSummary, BacktestSummary, BacktestVerdict, MarketRecommendationItem, Mt5CatalogItem, Mt5CatalogPage, MyMarket } from './mt5'
import { UseMarketButton, type MarketSwitchGuards, type SwitchMarketRequest } from './use-market'

const card = 'rounded-xl border border-line bg-panel p-4 sm:p-5'
const btn = 'inline-flex min-h-9 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-2.5 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] disabled:cursor-not-allowed disabled:opacity-50'

function formatPf(seg: BacktestSegmentSummary): string {
  if (seg.profitFactorInfinite) return '∞'
  return seg.profitFactor === null ? '0.00' : seg.profitFactor.toFixed(2)
}

function getEffectiveVerdict(res: BacktestResult): BacktestVerdict {
  const raw = String(res.verdict || res.status || '').toUpperCase()
  if (raw === 'GREAT' || raw === 'PASSED') return 'GREAT'
  if (raw === 'GOOD') return 'GOOD'
  return 'FAILED'
}

function backtestBadge(res?: BacktestResult): { label: string; cls: string } | null {
  if (!res) return null
  if (res.expired || res.configChanged) {
    return { label: 'FAILED', cls: 'border-amber/30 bg-[#32281f] text-amber' }
  }
  const v = getEffectiveVerdict(res)
  if (v === 'GREAT') return { label: 'GREAT', cls: 'border-mint/30 bg-[#1a2d29] text-mint' }
  if (v === 'GOOD') return { label: 'GOOD', cls: 'border-amber/30 bg-[#32281f] text-amber' }
  return { label: 'FAILED', cls: 'border-rose/30 bg-[#33222d] text-rose' }
}

const VERDICT_RANK: Record<BacktestVerdict, number> = {
  GREAT: 0,
  GOOD: 1,
  FAILED: 2,
}

function buildWarnings(symbol: string, rec?: MarketRecommendationItem, open?: boolean, bt?: BacktestResult): string[] {
  const warnings: string[] = []
  const btValid = Boolean(bt ? (getEffectiveVerdict(bt) !== 'FAILED' && !bt.isResearch && !bt.expired && !bt.configChanged) : rec?.backtested)
  if (rec) {
    warnings.push(...rec.reasons)
  } else if (open === false) {
    warnings.push('Market is closed or its quote is stale.')
  }
  if (!btValid) {
    warnings.push('No valid passing backtest — the bot cannot start on it (manual demo orders remain allowed within limits).')
  }
  if (!rec) {
    warnings.push('Not scanned by Market recommendation yet.')
  }
  return warnings
}

function SegmentCard({ seg }: { seg: BacktestSegmentSummary }) {
  return <div className="rounded-lg border border-line bg-canvas p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-xs font-semibold text-ink">{seg.label}</p>
      <p className="font-mono text-[11px] text-muted">{seg.start} → {seg.end}</p>
    </div>
    <dl className="mt-2.5 grid grid-cols-2 gap-x-3 gap-y-2 text-xs sm:grid-cols-3">
      <div><dt className="text-muted">Trades</dt><dd className="font-mono font-semibold text-ink">{seg.trades} ({seg.wins}W/{seg.losses}L)</dd></div>
      <div><dt className="text-muted">Win rate</dt><dd className="font-mono font-semibold text-ink">{seg.winRatePct.toFixed(1)}%</dd></div>
      <div><dt className="text-muted">Profit factor</dt><dd className="font-mono font-semibold text-ink">{formatPf(seg)}</dd></div>
      <div><dt className="text-muted">Net result</dt><dd className={`font-mono font-semibold ${seg.netAbs > 0 ? 'text-mint' : seg.netAbs < 0 ? 'text-rose' : 'text-ink'}`}>{seg.netAbs >= 0 ? '+' : ''}{seg.netAbs.toFixed(2)} ({seg.netPct >= 0 ? '+' : ''}{seg.netPct.toFixed(2)}%)</dd></div>
      <div><dt className="text-muted">Max drawdown</dt><dd className={`font-mono font-semibold ${seg.maxDdPct > 10 ? 'text-rose' : 'text-ink'}`}>{seg.maxDdPct.toFixed(2)}%</dd></div>
      <div><dt className="text-muted">Skipped</dt><dd className="font-mono font-semibold text-ink">{seg.skipped} <span className="font-normal text-muted">(risk {seg.skippedRisk})</span></dd></div>
    </dl>
  </div>
}

export function MarketSearchBar({
  connected,
  myMarkets,
  activeBotSymbol,
  recommendations,
  backtestResults,
  backtestBusy,
  switchGuards,
  listMt5Markets,
  onAddMarket,
  onRequestSwitch,
  onRunBacktest,
}: {
  connected: boolean
  myMarkets: MyMarket[]
  activeBotSymbol: string | null
  recommendations?: MarketRecommendationItem[]
  backtestResults?: Record<string, BacktestResult>
  backtestBusy?: boolean
  switchGuards: MarketSwitchGuards
  listMt5Markets: (params: { search?: string; category?: string; page?: number }, signal?: AbortSignal) => Promise<Mt5CatalogPage>
  onAddMarket: (item: Mt5CatalogItem) => void
  onRequestSwitch: (req: SwitchMarketRequest) => void
  onRunBacktest?: (symbol: string) => void
}) {
  const [search, setSearch] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<Mt5CatalogItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<'none' | 'update_bridge' | 'failed'>('none')
  const wrapperRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const mySet = new Set(myMarkets.map((m) => m.symbol))
  const recMap = new Map((recommendations ?? []).map((r) => [r.symbol, r]))
  const trimmed = search.trim()

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      if (event.target instanceof Node && !wrapperRef.current?.contains(event.target)) {
        setOpen(false)
      }
    }
    document.addEventListener('pointerdown', handlePointerDown)
    return () => document.removeEventListener('pointerdown', handlePointerDown)
  }, [])

  useEffect(() => {
    if (!connected || trimmed.length < 2) {
      setResults([])
      setLoading(false)
      setError('none')
      if (trimmed.length === 0) setOpen(false)
      return
    }
    setOpen(true)
    setLoading(true)
    setError('none')
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const page = await listMt5Markets({ search: trimmed, category: 'All', page: 1 }, controller.signal)
        if (!controller.signal.aborted) {
          setResults(page.markets.slice(0, 10))
          setError('none')
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setResults([])
          setError(err instanceof Error && err.message === 'UPDATE_BRIDGE_REQUIRED' ? 'update_bridge' : 'failed')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, 300)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [connected, trimmed, listMt5Markets])

  const showDropdown = open && trimmed.length >= 2

  return <div
    ref={wrapperRef}
    className="relative"
    onKeyDown={(event) => {
      if (event.key === 'Escape' && showDropdown) {
        event.preventDefault()
        setOpen(false)
        inputRef.current?.focus()
      }
    }}
  >
    <label htmlFor="market-search-input" className="sr-only">Search MT5 markets to add</label>
    <input
      id="market-search-input"
      ref={inputRef}
      type="search"
      value={search}
      disabled={!connected}
      aria-expanded={showDropdown}
      aria-controls="market-search-results"
      aria-autocomplete="list"
      onFocus={() => { if (trimmed.length >= 2) setOpen(true) }}
      onChange={(e) => {
        const next = e.target.value
        setSearch(next)
        if (next.trim().length < 2) setOpen(false)
      }}
      placeholder={connected ? 'Search MT5 markets to add' : 'Connect MT5 to search markets'}
      className="min-h-11 w-full rounded-xl border border-line bg-panel px-4 text-sm text-ink placeholder:text-muted focus:border-violet focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:opacity-60"
    />

    {showDropdown && <div
      id="market-search-results"
      role="region"
      aria-label="Market search results"
      className="absolute right-0 left-0 z-20 mt-2 max-h-96 overflow-y-auto rounded-xl border border-line bg-panel p-2 shadow-xl"
    >
      {loading && <p role="status" className="px-3 py-3 text-sm text-muted">Searching…</p>}

      {!loading && error === 'update_bridge' && <div role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2.5 text-sm text-amber">
        <p className="font-semibold">Update your bridge</p>
        <p className="mt-0.5 text-xs">Your running mt5-bridge.py does not support market search yet. Update it in MCP Connector.</p>
      </div>}

      {!loading && error === 'failed' && <p role="alert" className="px-3 py-3 text-sm text-rose">Could not search MT5 markets right now.</p>}

      {!loading && error === 'none' && results.length === 0 && <p role="status" className="px-3 py-3 text-sm text-muted">No markets found.</p>}

      {!loading && error === 'none' && results.length > 0 && <ul className="divide-y divide-line">
        {results.map((item) => {
          const added = mySet.has(item.symbol)
          const rec = recMap.get(item.symbol)
          const isActive = activeBotSymbol === item.symbol
          return <li key={item.symbol} className="flex flex-wrap items-start justify-between gap-2 px-2 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-display text-sm font-bold text-ink">{item.symbol}</span>
                <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${item.open ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-line bg-canvas text-muted'}`}>
                  {item.open ? 'Open' : 'Closed'}
                </span>
              </div>
              <p className="mt-0.5 truncate text-xs text-muted">{item.description}</p>
            </div>
            <div className="flex flex-wrap items-start justify-end gap-2">
              <button
                type="button"
                className={btn}
                disabled={added}
                onClick={() => onAddMarket(item)}
              >{added ? 'Added' : 'Add'}</button>
              {onRunBacktest && <button
                type="button"
                className={btn}
                disabled={!connected || Boolean(backtestBusy)}
                onClick={() => {
                  setOpen(false)
                  onRunBacktest(item.symbol)
                }}
              >Backtest</button>}
              <UseMarketButton
                symbol={item.symbol}
                active={isActive}
                guards={switchGuards}
                onRequest={() => {
                  const bt = backtestResults?.[item.symbol]
                  const btValid = Boolean(bt ? (bt.status === 'PASSED' && bt.passed && !bt.expired && !bt.configChanged) : rec?.backtested)
                  setOpen(false)
                  onRequestSwitch({
                    symbol: item.symbol,
                    description: item.description,
                    category: item.category,
                    fromSearch: !added,
                    backtested: btValid,
                    open: item.open,
                    recommended: rec?.qualifies,
                    warnings: buildWarnings(item.symbol, rec, item.open, bt),
                  })
                }}
              />
            </div>
          </li>
        })}
      </ul>}
    </div>}
  </div>
}

export function MyMarketsSection({
  connected,
  myMarkets,
  selectedSymbol,
  activeBotSymbol,
  openPositionSymbols,
  unavailableSymbols,
  recommendations,
  backtestJob,
  backtestQueue,
  backtestSummary,
  backtestResults,
  backtestResearchResults,
  backtestQueueRemaining,
  backtestNotice,
  researchEquityInput,
  onResearchEquityChange,
  switchGuards,
  onRemoveMarket,
  onOpenOnTrade,
  onRequestSwitch,
  onRunBacktest,
  onRunBacktestAll,
  onRunBacktestAllBroker,
  onPauseQueue,
  onResumeQueue,
  onCancelBacktest,
  onCompareResult,
}: {
  connected: boolean
  myMarkets: MyMarket[]
  selectedSymbol: string
  activeBotSymbol: string | null
  openPositionSymbols: ReadonlySet<string>
  unavailableSymbols: ReadonlySet<string>
  recommendations?: MarketRecommendationItem[]
  backtestJob?: BacktestJob
  backtestQueue?: BacktestQueue
  backtestSummary?: BacktestSummary
  backtestResults?: Record<string, BacktestResult>
  backtestResearchResults?: Record<string, BacktestResult>
  backtestQueueRemaining?: number
  backtestNotice?: string
  researchEquityInput?: string
  onResearchEquityChange?: (val: string) => void
  switchGuards: MarketSwitchGuards
  onRemoveMarket: (symbol: string) => string | null
  onOpenOnTrade: (symbol: string) => void
  onRequestSwitch: (req: SwitchMarketRequest) => void
  onRunBacktest?: (symbol: string) => void
  onRunBacktestAll?: () => void
  onRunBacktestAllBroker?: () => void
  onPauseQueue?: () => void
  onResumeQueue?: () => void
  onCancelBacktest?: () => void
  onCompareResult?: (res: BacktestResult) => void
}) {
  const [removeNotice, setRemoveNotice] = useState('')
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null)
  const [verdictFilter, setVerdictFilter] = useState<'ALL' | BacktestVerdict>('ALL')
  const [sortBy, setSortBy] = useState<'recent' | 'symbol' | 'verdict' | 'net' | 'pf' | 'dd'>('recent')
  const [showResearch, setShowResearch] = useState(false)
  const recMap = new Map((recommendations ?? []).map((r) => [r.symbol, r]))
  const running = backtestJob?.status === 'running'
  const queuePaused = backtestQueue?.status === 'paused' && (backtestQueue.pendingCount ?? 0) > 0
  const activeResults = showResearch ? (backtestResearchResults ?? {}) : (backtestResults ?? {})
  const sortedResults = Object.values(activeResults)
    .filter((r) => verdictFilter === 'ALL' || getEffectiveVerdict(r) === verdictFilter)
    .sort((a, b) => {
      if (sortBy === 'symbol') return a.symbol.localeCompare(b.symbol)
      if (sortBy === 'verdict') return VERDICT_RANK[getEffectiveVerdict(a)] - VERDICT_RANK[getEffectiveVerdict(b)]
      if (sortBy === 'net') return (b.newer?.netAbs ?? -1e9) - (a.newer?.netAbs ?? -1e9)
      if (sortBy === 'pf') return (b.newer?.profitFactor ?? 0) - (a.newer?.profitFactor ?? 0)
      if (sortBy === 'dd') return (a.newer?.maxDdPct ?? 1e9) - (b.newer?.maxDdPct ?? 1e9)
      return b.testedAt - a.testedAt
    })

  function handleRemove(symbol: string) {
    const reason = onRemoveMarket(symbol)
    setRemoveNotice(reason || '')
  }

  return <section className={card} aria-labelledby="my-markets-title">
    <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="my-markets-title" className="text-base font-semibold">My markets <span className="ml-1 text-muted">({myMarkets.length})</span></h2>
        <p className="text-xs text-muted">Verdicts (after costs): <strong className="text-mint">GREAT</strong> (newest PF ≥ 1.2), <strong className="text-amber">GOOD</strong> (newest PF ≥ 1.1, demo trial), or <strong className="text-rose">FAILED</strong>. All results require ≥ 30 newest trades, positive older/newer net, and DD ≤ 10%.</p>
      </div>
      {onRunBacktestAll && <div className="flex flex-wrap items-center gap-2">
        {onResearchEquityChange && (
          <label className="flex items-center gap-1.5 text-[11px] text-muted" title="Optional research-only starting equity. Never unlocks the bot.">
            <span>Research equity</span>
            <input
              type="number"
              min="1"
              step="100"
              placeholder="Live"
              value={researchEquityInput ?? ''}
              onChange={(e) => onResearchEquityChange(e.target.value)}
              className="h-9 w-24 rounded-lg border border-line bg-canvas px-2 text-xs text-ink placeholder:text-muted/60"
            />
          </label>
        )}
        {running && onPauseQueue && backtestQueue?.status === 'running' && (
          <button type="button" className={btn} onClick={onPauseQueue}>Pause</button>
        )}
        {!running && queuePaused && onResumeQueue && (
          <button type="button" className={`${btn} border-mint/40 text-mint`} onClick={onResumeQueue}>Resume ({backtestQueue?.pendingCount})</button>
        )}
        {running && onCancelBacktest ? (
          <button type="button" className={`${btn} border-rose/40 text-rose`} onClick={onCancelBacktest}>Cancel</button>
        ) : (
          <>
            <button type="button" className={btn} disabled={!connected || myMarkets.length === 0} onClick={onRunBacktestAll}>Backtest my markets</button>
            {onRunBacktestAllBroker && (
              <button type="button" className={btn} disabled={!connected} onClick={onRunBacktestAllBroker}>Backtest all markets</button>
            )}
          </>
        )}
      </div>}
    </div>
    {researchEquityInput && Number(researchEquityInput) > 0 && (
      <p role="status" className="mb-3 rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">
        <strong>Research equity mode (${Number(researchEquityInput).toLocaleString()}):</strong> Results are for study only and saved separately. They <strong>never</strong> unlock the bot.
      </p>
    )}
    {backtestQueue && (backtestQueue.status === 'running' || backtestQueue.status === 'paused') && (
      <p role="status" className="mb-3 rounded-lg border border-violet/30 bg-[#241d34] px-3 py-2 text-xs text-ink">
        All-markets queue: <strong>{backtestQueue.status}</strong> · {backtestQueue.completedCount}/{backtestQueue.total} done · {backtestQueue.pendingCount} remaining
        {backtestQueue.errorCount > 0 && <span className="text-amber"> · {backtestQueue.errorCount} failed (skipped)</span>}
      </p>
    )}

    {running && backtestJob && <div role="status" className="mb-3 rounded-lg border border-violet/35 bg-[#241d34] px-3 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-violet">Backtesting {backtestJob.symbol}… {backtestJob.progress.toFixed(0)}%</span>
        <span className="text-muted">
          {backtestJob.stage}
          {typeof backtestQueueRemaining === 'number' && backtestQueueRemaining > 0 ? ` · ${backtestQueueRemaining} queued` : ''}
        </span>
      </div>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-canvas">
        <div className="h-full rounded-full bg-violet transition-all" style={{ width: `${Math.max(2, Math.min(100, backtestJob.progress))}%` }} />
      </div>
    </div>}

    {backtestNotice && <p role="status" className="mb-3 rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">{backtestNotice}</p>}
    {removeNotice && <p role="alert" className="mb-3 rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">{removeNotice}</p>}

    <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
      {myMarkets.map((item) => {
        const isUnavailable = unavailableSymbols.has(item.symbol)
        const isBotMarket = activeBotSymbol === item.symbol
        const hasOpenPos = openPositionSymbols.has(item.symbol)
        const isSelected = selectedSymbol === item.symbol
        const rec = recMap.get(item.symbol)
        const bt = backtestResults?.[item.symbol]
        const badge = backtestBadge(bt)
        const btValid = Boolean(bt ? (bt.status === 'PASSED' && bt.passed && !bt.expired && !bt.configChanged) : rec?.backtested)
        return <div key={item.symbol} className={`flex flex-col gap-2.5 rounded-lg border px-3 py-2.5 ${isSelected ? 'border-violet/60 bg-[#241d34]' : 'border-line bg-canvas'}`}>
          <div className="flex items-start justify-between gap-2">
            <button type="button" onClick={() => onOpenOnTrade(item.symbol)} className="min-w-0 flex-1 text-left">
              <span className="flex flex-wrap items-center gap-1.5 font-display text-sm font-bold text-ink">
                {item.symbol}
                {badge && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>{badge.label}</span>}
                {isUnavailable && <span className="rounded bg-[#33222d] px-1.5 py-0.5 text-[10px] font-bold text-rose">Unavailable</span>}
                {isBotMarket && <span className="rounded bg-[#29213d] px-1.5 py-0.5 text-[10px] font-bold text-violet">BOT</span>}
                {hasOpenPos && <span className="rounded bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">OPEN</span>}
              </span>
              <span className="mt-0.5 block truncate text-xs text-muted">{item.description || item.category || 'MT5 symbol'}</span>
            </button>
            <button
              type="button"
              className={btn}
              onClick={(event) => {
                event.stopPropagation()
                handleRemove(item.symbol)
              }}
              aria-label={`Remove ${item.symbol}`}
            >Remove</button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/60 pt-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {onRunBacktest && <button
                type="button"
                className={btn}
                disabled={!connected || running || isUnavailable}
                onClick={(event) => {
                  event.stopPropagation()
                  onRunBacktest(item.symbol)
                }}
              >Backtest</button>}
              {bt && <button
                type="button"
                className={btn}
                onClick={(event) => {
                  event.stopPropagation()
                  if (onCompareResult && bt.strategies) {
                    onCompareResult(bt)
                  } else {
                    setExpandedSymbol((prev) => (prev === item.symbol ? null : item.symbol))
                  }
                }}
              >{bt.strategies ? 'Compare' : (expandedSymbol === item.symbol ? 'Hide' : 'Results')}</button>}
            </div>
            <UseMarketButton
              symbol={item.symbol}
              active={isBotMarket}
              guards={switchGuards}
              unavailable={isUnavailable}
              onRequest={() => onRequestSwitch({
                symbol: item.symbol,
                description: item.description,
                category: item.category,
                backtested: btValid,
                open: rec?.open,
                recommended: rec?.qualifies,
                warnings: buildWarnings(item.symbol, rec, rec?.open, bt),
              })}
            />
          </div>
        </div>
      })}
    </div>

    {(Object.keys(backtestResults ?? {}).length > 0 || Object.keys(backtestResearchResults ?? {}).length > 0) && <div className="mt-4 border-t border-line pt-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Backtest results</h3>
          {backtestSummary && (
            <p className="mt-0.5 text-[11px] text-muted">
              {backtestSummary.marketsTested} markets · {backtestSummary.strategiesTested} strategies tested · <strong className="text-mint">{backtestSummary.greatStrategies ?? 0} GREAT</strong> · <strong className="text-amber">{backtestSummary.goodStrategies} GOOD</strong>. {backtestSummary.warning}
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {Object.keys(backtestResearchResults ?? {}).length > 0 && (
            <button type="button" className={btn} onClick={() => setShowResearch((v) => !v)}>
              {showResearch ? 'Showing: Research only' : 'Showing: Live equity'}
            </button>
          )}
          <select value={verdictFilter} onChange={(e) => setVerdictFilter(e.target.value as 'ALL' | BacktestVerdict)} className="h-9 rounded-lg border border-line bg-canvas px-2 text-xs text-ink">
            <option value="ALL">All verdicts</option>
            <option value="GREAT">GREAT</option>
            <option value="GOOD">GOOD</option>
            <option value="FAILED">FAILED</option>
          </select>
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value as typeof sortBy)} className="h-9 rounded-lg border border-line bg-canvas px-2 text-xs text-ink">
            <option value="recent">Sort: Recent</option>
            <option value="verdict">Sort: Verdict</option>
            <option value="symbol">Sort: Symbol</option>
            <option value="net">Sort: Net result</option>
            <option value="pf">Sort: Profit factor</option>
            <option value="dd">Sort: Lowest DD</option>
          </select>
        </div>
      </div>
      <div className="space-y-3">
        {sortedResults.length === 0 && <p className="text-xs text-muted">No results match this filter.</p>}
        {sortedResults
          .filter((res) => expandedSymbol === null || expandedSymbol === res.symbol)
          .map((res) => {
            const badge = backtestBadge(res)
            return <div key={res.symbol} className="rounded-lg border border-line bg-[#181722] p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-display text-sm font-bold text-ink">{res.symbol}</span>
                  {badge && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>{badge.label}</span>}
                  {res.isResearch && <span className="rounded border border-amber/30 bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">RESEARCH ONLY</span>}
                  {res.summary && <span className="text-xs text-muted">{res.summary}</span>}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {res.strategies && onCompareResult && <button type="button" className={btn} onClick={() => onCompareResult(res)}>Compare all 4</button>}
                  <span className="text-[11px] text-muted">
                    Equity {res.equity.toFixed(2)} · {res.h1Bars} H1 / {res.h4Bars} H4 bars · {new Date(res.testedAt * 1000).toLocaleDateString()}
                  </span>
                </div>
              </div>
              {res.reasons.length > 0 && <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-amber">
                {res.reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>}
              {res.expired && <p className="mt-1.5 text-xs text-amber">This pass has expired (older than 30 days). Run a new backtest.</p>}
              {res.configChanged && <p className="mt-1.5 text-xs text-amber">Strategy, risk rules, or symbol costs changed. Run a new backtest.</p>}
              {(res.older || res.newer) && <div className="mt-3 grid gap-2.5 lg:grid-cols-2">
                {res.older && <SegmentCard seg={res.older} />}
                {res.newer && <SegmentCard seg={res.newer} />}
              </div>}
            </div>
          })}
      </div>
    </div>}
  </section>
}

export function BacktestComparisonDialog({
  result,
  activeStrategyId,
  switchGuards,
  busy,
  onUseStrategy,
  onClose,
}: {
  result: BacktestResult | null
  activeStrategyId?: string
  switchGuards: MarketSwitchGuards
  busy: boolean
  onUseStrategy: (symbol: string, strategyId: string) => void
  onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [confirmStrategyId, setConfirmStrategyId] = useState<string | null>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (result) {
      setConfirmStrategyId(null)
      if (!dialog.open) dialog.showModal()
    } else if (dialog.open) {
      dialog.close()
    }
  }, [result])

  if (!result) return null
  const strategies = result.strategies ? Object.values(result.strategies) : []
  const recommendedId = result.recommendedStrategyId ?? null
  const selectedId = result.selectedFromOlderId ?? null
  const confirmTarget = confirmStrategyId && result.strategies ? result.strategies[confirmStrategyId] : null
  const switchDisabledReason = !switchGuards.connected
    ? 'Connect MT5 first'
    : !switchGuards.isDemo
      ? 'Demo account only'
      : switchGuards.botRunning
        ? 'Stop the bot first'
        : switchGuards.botOpenPositions > 0
          ? 'Close open position first'
          : busy
            ? 'Switching…'
            : null

  return <dialog
    ref={dialogRef}
    aria-labelledby="bt-compare-title"
    onCancel={(event) => { event.preventDefault(); onClose() }}
    className="w-[min(96vw,960px)] rounded-2xl border border-line bg-panel p-0 text-ink backdrop:bg-black/70"
  >
    <div className="max-h-[88vh] overflow-y-auto p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-3">
        <div>
          <h2 id="bt-compare-title" className="font-display text-xl font-bold">Backtest comparison · {result.symbol}</h2>
          <p className="mt-1 text-xs text-muted">
            Chosen strictly from the older 70% segment, then verified on the newest 30%. Equity: {result.equity.toFixed(2)}.
          </p>
        </div>
        <button type="button" className={btn} onClick={onClose}>Close</button>
      </div>

      {result.dataCoverage && <div className="mt-4 rounded-xl border border-line bg-canvas p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">Data coverage (collected from MT5)</h3>
          {typeof result.terminalMaxBars === 'number' && result.terminalMaxBars > 0 && (
            <span className="font-mono text-[11px] text-muted">MT5 max bars: {result.terminalMaxBars.toLocaleString()}</span>
          )}
        </div>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[460px] text-left text-xs">
            <thead>
              <tr className="border-b border-line text-muted">
                <th className="py-1.5 pr-3 font-semibold">Timeframe</th>
                <th className="py-1.5 pr-3 font-semibold">First date</th>
                <th className="py-1.5 pr-3 font-semibold">Last date</th>
                <th className="py-1.5 pr-3 text-right font-semibold">Bars</th>
                <th className="py-1.5 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/60">
              {(['M15', 'H1', 'H4'] as const).map((tf) => {
                const cov = result.dataCoverage?.[tf]
                if (!cov) return null
                return <tr key={tf}>
                  <td className="py-1.5 pr-3 font-mono font-semibold text-ink">{tf}</td>
                  <td className="py-1.5 pr-3 font-mono text-muted">{cov.firstDate ?? '—'}</td>
                  <td className="py-1.5 pr-3 font-mono text-muted">{cov.lastDate ?? '—'}</td>
                  <td className="py-1.5 pr-3 text-right font-mono text-ink">{cov.barCount.toLocaleString()}</td>
                  <td className="py-1.5">
                    {cov.issue ? (
                      <div className="text-amber">
                        <p className="font-semibold">{cov.issue}</p>
                        {cov.fix && <p className="mt-0.5 text-[11px] text-amber/90">Fix: {cov.fix}</p>}
                      </div>
                    ) : (
                      <span className="font-semibold text-mint">OK ({cov.spanDays} days)</span>
                    )}
                  </td>
                </tr>
              })}
            </tbody>
          </table>
        </div>
      </div>}

      {recommendedId ? (
        <div role="status" className="mt-4 rounded-xl border border-mint/30 bg-[#1a2d29] px-4 py-3 text-sm text-mint">
          <strong className="font-bold">Recommended:</strong> {result.strategies?.[recommendedId]?.strategyName ?? recommendedId} passed both the older 70% selection and newest 30% check.
        </div>
      ) : (
        <div role="status" className="mt-4 rounded-xl border border-amber/30 bg-[#32281f] px-4 py-3 text-sm text-amber">
          <strong className="font-bold">No recommended strategy. Do not run the bot on this market.</strong>
          {result.reasons.length > 0 && <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-xs">
            {result.reasons.map((r) => <li key={r}>{r}</li>)}
          </ul>}
        </div>
      )}

      {confirmTarget && <div role="alert" className="mt-4 rounded-xl border border-violet/40 bg-[#241d34] p-4">
        <p className="text-sm font-semibold text-ink">
          {getEffectiveVerdict(confirmTarget) === 'GOOD'
            ? `Try ${confirmTarget.strategyName ?? confirmTarget.strategyId} on demo (${result.symbol})?`
            : `Switch active strategy to ${confirmTarget.strategyName ?? confirmTarget.strategyId} on ${result.symbol}?`}
        </p>
        <p className="mt-1 text-xs text-muted">
          The bot stays stopped until you press Start.
          {getEffectiveVerdict(confirmTarget) === 'GOOD' && (
            <strong className="ml-1 text-amber">Edge is thin and may be luck (profit factor between 1.1 and 1.2). Running it will be labeled Demo trial.</strong>
          )}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            className="min-h-10 rounded-lg bg-[#bc9aff] px-4 text-xs font-bold text-[#201137] hover:bg-[#ceb5ff] disabled:opacity-50"
            onClick={() => { onUseStrategy(result.symbol, confirmTarget.strategyId ?? ''); setConfirmStrategyId(null) }}
          >{busy ? 'Applying…' : getEffectiveVerdict(confirmTarget) === 'GOOD' ? 'Confirm demo trial' : 'Confirm strategy'}</button>
          <button type="button" className={btn} onClick={() => setConfirmStrategyId(null)}>Cancel</button>
        </div>
      </div>}

      <div className="mt-4 space-y-3">
        {strategies.map((s) => {
          const sid = s.strategyId ?? ''
          const v = getEffectiveVerdict(s)
          const isRecommended = sid === recommendedId
          const isOlderChoice = sid === selectedId
          const isCurrent = sid === activeStrategyId
          const hasValidPass = Boolean(
            (v === 'GREAT' || v === 'GOOD')
            && !result.isResearch && !s.isResearch
            && !result.expired && !s.expired && !s.configChanged
          )
          const disabledReason = switchDisabledReason ?? (
            result.isResearch || s.isResearch
              ? 'Research-equity only'
              : !hasValidPass
                ? (s.notEnoughData ? 'Not enough data to judge' : 'Strategy failed backtest')
                : null
          )
          const actionLabel = v === 'GOOD' ? 'Try on demo' : 'Use this strategy'
          const badge = backtestBadge(s)
          return <div key={sid} className={`rounded-xl border p-3.5 ${isRecommended ? 'border-mint/40 bg-[#182623]' : 'border-line bg-canvas'}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-display text-sm font-bold text-ink">{s.strategyName ?? sid}</h3>
                {badge && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>{badge.label}</span>}
                {s.usedM1 && <span className="rounded border border-line bg-panel px-1.5 py-0.5 text-[10px] font-semibold text-muted">M1 intrabar</span>}
                {isRecommended && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${v === 'GOOD' ? 'border-amber/40 bg-[#32281f] text-amber' : 'border-mint/40 bg-[#1f3b34] text-mint'}`}>{v === 'GOOD' ? 'Demo trial' : 'Recommended'}</span>}
                {isOlderChoice && !isRecommended && <span className="rounded border border-amber/30 bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">Best on older 70%</span>}
              </div>
              <div className="flex flex-col items-end gap-1">
                {isCurrent ? (
                  <span className="rounded-md border border-violet/40 bg-[#29213d] px-2.5 py-1 text-xs font-semibold text-violet">Active</span>
                ) : (
                  <button
                    type="button"
                    disabled={Boolean(disabledReason)}
                    className={btn}
                    onClick={() => setConfirmStrategyId(sid)}
                  >{actionLabel}</button>
                )}
                {!isCurrent && disabledReason && <span className="text-[11px] text-muted">{disabledReason}</span>}
              </div>
            </div>
            {(s.walkForward || s.stressTest || s.confidence95) && (
              <div className="mt-2 flex flex-wrap gap-2 text-[11px]">
                {s.walkForward && (
                  <span className={`rounded border px-2 py-0.5 ${s.walkForward.majorityProfitable ? 'border-mint/30 text-mint' : 'border-amber/30 text-amber'}`}>
                    Walk-forward: {s.walkForward.profitablePeriods}/{s.walkForward.activePeriods} profitable
                  </span>
                )}
                {s.stressTest && s.stressTest.netAbs !== null && (
                  <span className={`rounded border px-2 py-0.5 ${s.stressTest.profitable ? 'border-mint/30 text-mint' : 'border-rose/30 text-rose'}`}>
                    +50% costs: {s.stressTest.netAbs >= 0 ? '+' : ''}{s.stressTest.netAbs.toFixed(2)}
                  </span>
                )}
                {s.confidence95 && s.confidence95.count > 0 && (
                  <span className={`rounded border px-2 py-0.5 ${s.confidence95.aboveZero ? 'border-mint/30 text-mint' : 'border-amber/30 text-amber'}`}>
                    95% CI/trade: [{s.confidence95.low >= 0 ? '+' : ''}{s.confidence95.low.toFixed(2)}, {s.confidence95.high >= 0 ? '+' : ''}{s.confidence95.high.toFixed(2)}]
                  </span>
                )}
              </div>
            )}
            {s.reasons.length > 0 && <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-amber">
              {s.reasons.map((r) => <li key={r}>{r}</li>)}
            </ul>}
            {(s.older || s.newer) && <div className="mt-3 grid gap-2.5 lg:grid-cols-2">
              {s.older && <SegmentCard seg={s.older} />}
              {s.newer && <SegmentCard seg={s.newer} />}
            </div>}
          </div>
        })}
      </div>
    </div>
  </dialog>
}
