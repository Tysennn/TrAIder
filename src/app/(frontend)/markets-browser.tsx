'use client'

import { useEffect, useRef, useState } from 'react'
import type { BacktestJob, BacktestResult, BacktestSegmentSummary, MarketRecommendationItem, Mt5CatalogItem, Mt5CatalogPage, MyMarket } from './mt5'
import { UseMarketButton, type MarketSwitchGuards, type SwitchMarketRequest } from './use-market'

const card = 'rounded-xl border border-line bg-panel p-4 sm:p-5'
const btn = 'inline-flex min-h-9 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-2.5 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] disabled:cursor-not-allowed disabled:opacity-50'

function formatPf(seg: BacktestSegmentSummary): string {
  if (seg.profitFactorInfinite) return '∞'
  return seg.profitFactor === null ? '0.00' : seg.profitFactor.toFixed(2)
}

function backtestBadge(res?: BacktestResult): { label: string; cls: string } | null {
  if (!res) return null
  if (res.status === 'PASSED' && res.passed && !res.expired && !res.configChanged) {
    return { label: 'PASSED', cls: 'border-mint/30 bg-[#1a2d29] text-mint' }
  }
  if (res.status === 'PASSED' && (res.expired || res.configChanged)) {
    return { label: 'EXPIRED', cls: 'border-amber/30 bg-[#32281f] text-amber' }
  }
  if (res.status === 'NOT_ENOUGH_DATA') {
    return { label: 'NOT ENOUGH DATA', cls: 'border-amber/30 bg-[#32281f] text-amber' }
  }
  return { label: 'FAILED', cls: 'border-rose/30 bg-[#33222d] text-rose' }
}

function buildWarnings(symbol: string, rec?: MarketRecommendationItem, open?: boolean, bt?: BacktestResult): string[] {
  const warnings: string[] = []
  const btValid = Boolean(bt ? (bt.status === 'PASSED' && bt.passed && !bt.expired && !bt.configChanged) : rec?.backtested)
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
  backtestResults,
  backtestQueueRemaining,
  backtestNotice,
  switchGuards,
  onRemoveMarket,
  onOpenOnTrade,
  onRequestSwitch,
  onRunBacktest,
  onRunBacktestAll,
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
  backtestResults?: Record<string, BacktestResult>
  backtestQueueRemaining?: number
  backtestNotice?: string
  switchGuards: MarketSwitchGuards
  onRemoveMarket: (symbol: string) => string | null
  onOpenOnTrade: (symbol: string) => void
  onRequestSwitch: (req: SwitchMarketRequest) => void
  onRunBacktest?: (symbol: string) => void
  onRunBacktestAll?: () => void
  onCancelBacktest?: () => void
  onCompareResult?: (res: BacktestResult) => void
}) {
  const [removeNotice, setRemoveNotice] = useState('')
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null)
  const recMap = new Map((recommendations ?? []).map((r) => [r.symbol, r]))
  const running = backtestJob?.status === 'running'
  const sortedResults = Object.values(backtestResults ?? {}).sort((a, b) => b.testedAt - a.testedAt)

  function handleRemove(symbol: string) {
    const reason = onRemoveMarket(symbol)
    setRemoveNotice(reason || '')
  }

  return <section className={card} aria-labelledby="my-markets-title">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 id="my-markets-title" className="text-base font-semibold">My markets <span className="ml-1 text-muted">({myMarkets.length})</span></h2>
        <p className="text-xs text-muted">Shared across the Trade chart, Decision Log, Knowledge Base, and Strategy Chat. The bot can start only on markets with a valid passing backtest (30-day expiry).</p>
      </div>
      {onRunBacktestAll && <div className="flex flex-wrap items-center gap-2">
        {running && onCancelBacktest
          ? <button type="button" className={`${btn} border-rose/40 text-rose`} onClick={onCancelBacktest}>Cancel backtest</button>
          : <button type="button" className={btn} disabled={!connected || myMarkets.length === 0} onClick={onRunBacktestAll}>Backtest my markets</button>}
      </div>}
    </div>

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

    {sortedResults.length > 0 && <div className="mt-4 border-t border-line pt-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">Backtest results</h3>
        <p className="text-[11px] text-muted">Pass requires newest 30%: ≥30 trades, net &gt; 0, PF ≥ 1.2, DD ≤ 10%, and older 70% profitable. Expires after 30 days or rule/cost change.</p>
      </div>
      <div className="space-y-3">
        {sortedResults
          .filter((res) => expandedSymbol === null || expandedSymbol === res.symbol)
          .map((res) => {
            const badge = backtestBadge(res)
            return <div key={res.symbol} className="rounded-lg border border-line bg-[#181722] p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-display text-sm font-bold text-ink">{res.symbol}</span>
                  {badge && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>{badge.label}</span>}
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
          Switch active strategy to {confirmTarget.strategyName ?? confirmTarget.strategyId} on {result.symbol}?
        </p>
        <p className="mt-1 text-xs text-muted">
          The bot will stay stopped after switching.
          {!confirmTarget.passed && ' This strategy did not pass backtesting, so the bridge will block starting the bot on it.'}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            className="min-h-10 rounded-lg bg-[#bc9aff] px-4 text-xs font-bold text-[#201137] hover:bg-[#ceb5ff] disabled:opacity-50"
            onClick={() => { onUseStrategy(result.symbol, confirmTarget.strategyId ?? ''); setConfirmStrategyId(null) }}
          >{busy ? 'Applying…' : 'Confirm strategy'}</button>
          <button type="button" className={btn} onClick={() => setConfirmStrategyId(null)}>Cancel</button>
        </div>
      </div>}

      <div className="mt-4 space-y-3">
        {strategies.map((s) => {
          const sid = s.strategyId ?? ''
          const isRecommended = sid === recommendedId
          const isOlderChoice = sid === selectedId
          const isCurrent = sid === activeStrategyId
          const hasValidPass = Boolean(s.status === 'PASSED' && s.passed && !result.expired && !s.expired && !s.configChanged)
          const disabledReason = switchDisabledReason ?? (!hasValidPass ? 'Requires a valid passing backtest' : null)
          const badge = backtestBadge(s)
          return <div key={sid} className={`rounded-xl border p-3.5 ${isRecommended ? 'border-mint/40 bg-[#182623]' : 'border-line bg-canvas'}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-display text-sm font-bold text-ink">{s.strategyName ?? sid}</h3>
                {badge && <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>{badge.label}</span>}
                {isRecommended && <span className="rounded border border-mint/40 bg-[#1f3b34] px-1.5 py-0.5 text-[10px] font-bold text-mint">Recommended</span>}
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
                  >Use this strategy</button>
                )}
                {!isCurrent && disabledReason && <span className="text-[11px] text-muted">{disabledReason}</span>}
              </div>
            </div>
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
