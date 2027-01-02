'use client'

import { useEffect, useState, type FormEvent } from 'react'
import {
  patternBiases,
  patternTypes,
  scopePairs,
  scopeTimeframes,
  statCategories,
  type MarketPatternItem,
  type MarketStatItem,
  type PatternBias,
  type PatternType,
  type ScopePair,
  type ScopeTimeframe,
  type StatCategory,
  type TradingStrategyItem,
} from '@/lib/knowledge'
import type { BacktestResult } from './mt5'

const STRATEGY_ID_BY_NAME: Record<string, string> = {
  'trend breakout': 'trend_breakout',
  'london range breakout': 'london_range_breakout',
  'range reversion': 'range_reversion',
  'trend pullback': 'trend_pullback',
}

const panel = 'min-w-0 rounded-[18px] border border-line bg-panel'
const field = 'mt-1.5 block min-h-11 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink placeholder:text-muted/60 focus:border-violet'
const primaryBtn = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-workspace-lavender px-4 text-sm font-bold text-workspace-on-lavender hover:bg-workspace-lavender-hover disabled:opacity-60'
const secondaryBtn = 'inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg border border-line bg-[#3c3a37] px-3 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642]'

export default function KnowledgeBase({
  selectedPair,
  availablePairs,
  backtestResults,
}: {
  selectedPair: ScopePair
  availablePairs?: readonly string[]
  backtestResults?: Record<string, BacktestResult>
}) {
  const pairOptions = availablePairs && availablePairs.length ? ['ALL', ...availablePairs] : [...scopePairs]
  const [tab, setTab] = useState<'stats' | 'patterns' | 'strategies'>('stats')
  const [stats, setStats] = useState<MarketStatItem[]>([])
  const [patterns, setPatterns] = useState<MarketPatternItem[]>([])
  const [strategies, setStrategies] = useState<TradingStrategyItem[]>([])
  const [loading, setLoading] = useState(true)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Stat form state
  const [statTitle, setStatTitle] = useState('')
  const [statPair, setStatPair] = useState<ScopePair>(selectedPair)
  const [statCategory, setStatCategory] = useState<StatCategory>('Volatility')
  const [statTimeframe, setStatTimeframe] = useState<ScopeTimeframe>('1H')
  const [statValue, setStatValue] = useState('')
  const [statSummary, setStatSummary] = useState('')
  const [statSource, setStatSource] = useState('')
  const [statJson, setStatJson] = useState('')

  // Pattern form state
  const [patName, setPatName] = useState('')
  const [patType, setPatType] = useState<PatternType>('Price Action')
  const [patBias, setPatBias] = useState<PatternBias>('Bullish')
  const [patPairs, setPatPairs] = useState<string>(selectedPair)
  const [patTimeframe, setPatTimeframe] = useState<ScopeTimeframe>('1H')
  const [patHowToRead, setPatHowToRead] = useState('')
  const [patEntry, setPatEntry] = useState('')
  const [patInvalidation, setPatInvalidation] = useState('')
  const [patWeight, setPatWeight] = useState(75)

  async function loadAll() {
    setLoading(true)
    setError('')
    try {
      const [statsRes, patRes, stratRes] = await Promise.all([
        fetch('/api/market-stats', { cache: 'no-store' }),
        fetch('/api/market-patterns', { cache: 'no-store' }),
        fetch('/api/trading-strategies', { cache: 'no-store' }),
      ])
      if (!statsRes.ok || !patRes.ok || !stratRes.ok) throw new Error()
      const statsJson = await statsRes.json() as { stats: MarketStatItem[] }
      const patJson = await patRes.json() as { patterns: MarketPatternItem[] }
      const stratJson = await stratRes.json() as { strategies: TradingStrategyItem[] }
      setStats(statsJson.stats)
      setPatterns(patJson.patterns)
      setStrategies(stratJson.strategies)
    } catch {
      setError('Unable to load saved statistics and patterns. Check your database connection.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadAll()
  }, [])

  async function submitStat(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    setStatus('')
    try {
      const res = await fetch('/api/market-stats', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: statTitle,
          pair: statPair,
          category: statCategory,
          timeframe: statTimeframe,
          metricValue: statValue,
          summary: statSummary,
          source: statSource,
          dataPoints: statJson.trim() || undefined,
          active: true,
        }),
      })
      const json = await res.json() as { error?: string }
      if (!res.ok) {
        setError(json.error || 'Could not save statistic.')
        return
      }
      setStatTitle('')
      setStatValue('')
      setStatSummary('')
      setStatSource('')
      setStatJson('')
      setStatus('Statistic saved. Your AI and Strategy Chat can now read it.')
      await loadAll()
    } catch {
      setError('Could not save statistic.')
    } finally {
      setBusy(false)
    }
  }

  async function submitPattern(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    setStatus('')
    try {
      const res = await fetch('/api/market-patterns', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: patName,
          patternType: patType,
          bias: patBias,
          pairs: patPairs || 'ALL',
          timeframe: patTimeframe,
          howToRead: patHowToRead,
          entryRules: patEntry,
          invalidationRules: patInvalidation,
          confidenceWeight: patWeight,
          active: true,
        }),
      })
      const json = await res.json() as { error?: string }
      if (!res.ok) {
        setError(json.error || 'Could not save market pattern.')
        return
      }
      setPatName('')
      setPatHowToRead('')
      setPatEntry('')
      setPatInvalidation('')
      setPatWeight(75)
      setStatus('Pattern saved. Your AI and Strategy Chat can now use it to read the market.')
      await loadAll()
    } catch {
      setError('Could not save market pattern.')
    } finally {
      setBusy(false)
    }
  }

  async function toggleItem(kind: 'market-stats' | 'market-patterns', id: string, active: boolean) {
    setError('')
    const res = await fetch(`/api/${kind}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, active }),
    })
    if (!res.ok) {
      setError('Unable to update status.')
      return
    }
    await loadAll()
  }

  async function deleteItem(kind: 'market-stats' | 'market-patterns', id: string) {
    setError('')
    const res = await fetch(`/api/${kind}?id=${encodeURIComponent(id)}`, { method: 'DELETE' })
    if (!res.ok) {
      setError('Unable to delete entry.')
      return
    }
    await loadAll()
  }

  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Knowledge sections">
        <button role="tab" type="button" aria-selected={tab === 'stats'} onClick={() => setTab('stats')}
          className={`min-h-11 rounded-lg border px-4 text-sm font-semibold ${tab === 'stats' ? 'border-[#ceb3ff] bg-[#e4d3ff] text-[#352055]' : 'border-line bg-panel text-ink hover:border-violet/60'}`}>
          Forex Statistics ({stats.length})
        </button>
        <button role="tab" type="button" aria-selected={tab === 'patterns'} onClick={() => setTab('patterns')}
          className={`min-h-11 rounded-lg border px-4 text-sm font-semibold ${tab === 'patterns' ? 'border-[#ceb3ff] bg-[#e4d3ff] text-[#352055]' : 'border-line bg-panel text-ink hover:border-violet/60'}`}>
          Market Patterns ({patterns.length})
        </button>
        <button role="tab" type="button" aria-selected={tab === 'strategies'} onClick={() => setTab('strategies')}
          className={`min-h-11 rounded-lg border px-4 text-sm font-semibold ${tab === 'strategies' ? 'border-[#ceb3ff] bg-[#e4d3ff] text-[#352055]' : 'border-line bg-panel text-ink hover:border-violet/60'}`}>
          Strategies ({strategies.length})
        </button>
      </div>
      <a href="/admin" className={secondaryBtn}>Manage in Payload Admin</a>
    </div>

    {error && <p role="alert" className="rounded-xl border border-rose/40 bg-[#33222d] px-4 py-3 text-sm text-rose">{error}</p>}
    {status && <p role="status" className="rounded-xl border border-mint/40 bg-[#1a2d29] px-4 py-3 text-sm text-mint">{status}</p>}

    {tab === 'strategies' ? <section className={`${panel} space-y-4 p-5`} aria-label="Trading strategy library">
      <div>
        <h2 className="font-display text-xl font-bold">Strategy Library</h2>
        <p className="mt-1 text-sm text-muted">
          All four built-in strategies are stored in <span className="font-mono text-ink">TradingStrategies</span> once (no duplicates).
          Editing text here <strong className="text-ink">never</strong> changes what the MT5 bridge bot executes — rules are fixed inside the bridge.
        </p>
      </div>
      {loading ? <p className="text-sm text-muted">Loading strategies…</p> : !strategies.length ? (
        <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-muted">No strategies loaded.</p>
      ) : <div className="grid gap-3 lg:grid-cols-2">
        {strategies.map((item) => {
          const sid = STRATEGY_ID_BY_NAME[item.name.trim().toLowerCase()]
          const marketStatuses = sid && backtestResults
            ? Object.values(backtestResults).map((root) => {
                const entry = root.strategies?.[sid] ?? (sid === 'trend_breakout' ? root : undefined)
                if (!entry) return null
                const rawV = String(entry.verdict || entry.status || '').toUpperCase()
                const expired = Boolean(root.expired || entry.expired || entry.configChanged)
                const label = expired ? 'FAILED' : (rawV === 'GREAT' || rawV === 'PASSED') ? 'GREAT' : rawV === 'GOOD' ? 'GOOD' : 'FAILED'
                return {
                  symbol: root.symbol,
                  label,
                  cls: label === 'GREAT' ? 'border-mint/30 bg-[#1a2d29] text-mint' : label === 'GOOD' ? 'border-amber/30 bg-[#32281f] text-amber' : 'border-rose/30 bg-[#33222d] text-rose',
                }
              }).filter((x): x is { symbol: string; label: string; cls: string } => x !== null)
            : []
          return <article key={item.id} className="rounded-xl border border-line bg-canvas p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-display text-base font-bold text-ink">{item.name}</h3>
                <p className="mt-1 flex flex-wrap gap-1.5 text-xs">
                  <span className="rounded border border-amber/30 bg-[#32281f] px-2 py-0.5 font-semibold text-amber">Unproven until tested</span>
                  <span className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-muted">{item.timeframe} · {item.direction}</span>
                </p>
              </div>
              <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${item.status === 'Active' ? 'border-mint/30 bg-[#1a2d29] text-mint' : 'border-line text-muted'}`}>{item.status}</span>
            </div>
            <p className="mt-3 text-sm leading-relaxed text-ink/90"><strong className="font-semibold text-ink">Rules:</strong> {item.rules}</p>
            {item.riskRules && <p className="mt-2 text-xs leading-relaxed text-muted"><strong className="font-semibold text-ink">Risk rules:</strong> {item.riskRules}</p>}
            <div className="mt-3 border-t border-line/60 pt-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">Latest test status per market</p>
              {marketStatuses.length === 0 ? (
                <p className="mt-1 text-xs text-muted">Not tested yet. Run a backtest on the Markets page.</p>
              ) : <div className="mt-1.5 flex flex-wrap gap-1.5">
                {marketStatuses.map((ms) => (
                  <span key={ms.symbol} className={`rounded border px-2 py-0.5 font-mono text-[11px] font-semibold ${ms.cls}`}>{ms.symbol}: {ms.label}</span>
                ))}
              </div>}
            </div>
          </article>
        })}
      </div>}
    </section> : tab === 'stats' ? <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
      <form onSubmit={submitStat} className={`${panel} space-y-3 p-5`}>
        <div>
          <h2 className="font-display text-xl font-bold">Add Forex Statistic</h2>
          <p className="mt-1 text-sm text-muted">Insert win rates, volatility averages, correlations, seasonality, or raw JSON metrics for your AI bot.</p>
        </div>
        <label className="block text-sm font-medium text-muted">Title
          <input required value={statTitle} onChange={(e) => setStatTitle(e.target.value)} placeholder="EUR/USD London/NY Overlap Range" className={field}/>
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block text-sm font-medium text-muted">Pair
            <select value={statPair} onChange={(e) => setStatPair(e.target.value as ScopePair)} className={field}>
              {pairOptions.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-muted">Category
            <select value={statCategory} onChange={(e) => setStatCategory(e.target.value as StatCategory)} className={field}>
              {statCategories.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-muted">Timeframe
            <select value={statTimeframe} onChange={(e) => setStatTimeframe(e.target.value as ScopeTimeframe)} className={field}>
              {scopeTimeframes.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-medium text-muted">Value / Metric
            <input required value={statValue} onChange={(e) => setStatValue(e.target.value)} placeholder="e.g. 64.2% win rate, 78 pips avg" className={field}/>
          </label>
          <label className="block text-sm font-medium text-muted">Source (optional)
            <input value={statSource} onChange={(e) => setStatSource(e.target.value)} placeholder="MT5 backtest 2024–2026" className={field}/>
          </label>
        </div>
        <label className="block text-sm font-medium text-muted">How the AI should interpret this statistic
          <textarea required rows={3} value={statSummary} onChange={(e) => setStatSummary(e.target.value)} placeholder="Describe what this metric means and when it applies..." className={field}/>
        </label>
        <label className="block text-sm font-medium text-muted">Structured Data JSON (optional)
          <textarea rows={3} value={statJson} onChange={(e) => setStatJson(e.target.value)} placeholder='{"avgPips": 78, "sampleSize": 250}' className={`${field} font-mono text-xs`}/>
        </label>
        <button type="submit" disabled={busy} className={primaryBtn}>{busy ? 'Saving…' : 'Save Statistic'}</button>
      </form>

      <section className={`${panel} p-5`} aria-label="Saved forex statistics">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="font-display text-xl font-bold">Saved Statistics</h2>
          <span className="font-mono text-xs text-muted">{stats.filter((s) => s.active).length} active for AI</span>
        </div>
        {loading ? <p className="text-sm text-muted">Loading statistics…</p> : !stats.length ? (
          <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-muted">No statistics inserted yet. Add your first metric on the left to feed it into your AI and Strategy Chat.</p>
        ) : <div className="space-y-3">
          {stats.map((item) => <article key={item.id} className="rounded-xl border border-line bg-canvas p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold text-ink">{item.title}</h3>
                <p className="mt-1 flex flex-wrap gap-1.5 text-xs">
                  <span className="rounded border border-violet/30 bg-[#29223b] px-2 py-0.5 text-violet">{item.pair}</span>
                  <span className="rounded border border-line bg-panel px-2 py-0.5 text-muted">{item.category}</span>
                  <span className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-muted">{item.timeframe}</span>
                  <span className={`rounded border px-2 py-0.5 font-semibold ${item.active ? 'border-mint/30 bg-[#1a2d29] text-mint' : 'border-line text-muted'}`}>{item.active ? 'Active' : 'Paused'}</span>
                </p>
              </div>
              <span className="font-mono text-sm font-bold text-mint">{item.metricValue}</span>
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-muted">{item.summary}</p>
            {item.source && <p className="mt-1.5 text-xs text-muted/80">Source: {item.source}</p>}
            {item.dataPoints !== undefined && item.dataPoints !== null && (
              <pre className="mt-2 overflow-auto rounded-lg border border-line bg-panel p-2.5 font-mono text-xs text-violet">{JSON.stringify(item.dataPoints, null, 2)}</pre>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => toggleItem('market-stats', item.id, !item.active)} className={secondaryBtn}>{item.active ? 'Pause for AI' : 'Activate for AI'}</button>
              <button type="button" onClick={() => deleteItem('market-stats', item.id)} className={`${secondaryBtn} text-rose hover:border-rose/60`}>Delete</button>
            </div>
          </article>)}
        </div>}
      </section>
    </div> : <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
      <form onSubmit={submitPattern} className={`${panel} space-y-3 p-5`}>
        <div>
          <h2 className="font-display text-xl font-bold">Add Market Reading Pattern</h2>
          <p className="mt-1 text-sm text-muted">Teach your AI how to read specific candlestick, chart, price action, or structure setups.</p>
        </div>
        <label className="block text-sm font-medium text-muted">Pattern Name
          <input required value={patName} onChange={(e) => setPatName(e.target.value)} placeholder="Bullish Engulfing at Demand Zone" className={field}/>
        </label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block text-sm font-medium text-muted">Type
            <select value={patType} onChange={(e) => setPatType(e.target.value as PatternType)} className={field}>
              {patternTypes.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-muted">Bias
            <select value={patBias} onChange={(e) => setPatBias(e.target.value as PatternBias)} className={field}>
              {patternBiases.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium text-muted">Timeframe
            <select value={patTimeframe} onChange={(e) => setPatTimeframe(e.target.value as ScopeTimeframe)} className={field}>
              {scopeTimeframes.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-medium text-muted">Pairs (comma-separated or ALL)
            <input value={patPairs} onChange={(e) => setPatPairs(e.target.value)} placeholder="ALL or EUR/USD, GBP/USD" className={field}/>
          </label>
          <label className="block text-sm font-medium text-muted">Confidence Weight ({patWeight}%)
            <input type="range" min={0} max={100} value={patWeight} onChange={(e) => setPatWeight(Number(e.target.value))} className="mt-4 w-full accent-[#b995ff]"/>
          </label>
        </div>
        <label className="block text-sm font-medium text-muted">How to Read This Pattern
          <textarea required rows={3} value={patHowToRead} onChange={(e) => setPatHowToRead(e.target.value)} placeholder="Explain step-by-step how to spot this setup and read market context..." className={field}/>
        </label>
        <label className="block text-sm font-medium text-muted">Entry Confirmation Rules (optional)
          <textarea rows={2} value={patEntry} onChange={(e) => setPatEntry(e.target.value)} placeholder="e.g. Wait for candle close above structure high with rising volume" className={field}/>
        </label>
        <label className="block text-sm font-medium text-muted">Invalidation / Exit Rules (optional)
          <textarea rows={2} value={patInvalidation} onChange={(e) => setPatInvalidation(e.target.value)} placeholder="e.g. Invalidate if price closes below the demand wick" className={field}/>
        </label>
        <button type="submit" disabled={busy} className={primaryBtn}>{busy ? 'Saving…' : 'Save Pattern'}</button>
      </form>

      <section className={`${panel} p-5`} aria-label="Saved market patterns">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="font-display text-xl font-bold">Saved Patterns</h2>
          <span className="font-mono text-xs text-muted">{patterns.filter((p) => p.active).length} active for AI</span>
        </div>
        {loading ? <p className="text-sm text-muted">Loading patterns…</p> : !patterns.length ? (
          <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-muted">No market patterns added yet. Teach your AI how to read price action and setups using the form.</p>
        ) : <div className="space-y-3">
          {patterns.map((item) => <article key={item.id} className="rounded-xl border border-line bg-canvas p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold text-ink">{item.name}</h3>
                <p className="mt-1 flex flex-wrap gap-1.5 text-xs">
                  <span className="rounded border border-violet/30 bg-[#29223b] px-2 py-0.5 text-violet">{item.patternType}</span>
                  <span className="rounded border border-line bg-panel px-2 py-0.5 text-ink">{item.bias}</span>
                  <span className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-muted">{item.pairs} · {item.timeframe}</span>
                  <span className={`rounded border px-2 py-0.5 font-semibold ${item.active ? 'border-mint/30 bg-[#1a2d29] text-mint' : 'border-line text-muted'}`}>{item.active ? 'Active' : 'Paused'}</span>
                </p>
              </div>
              <span className="font-mono text-sm font-bold text-violet">{item.confidenceWeight}% weight</span>
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-muted">{item.howToRead}</p>
            {item.entryRules && <p className="mt-2 text-xs text-mint"><strong className="font-semibold">Entry:</strong> {item.entryRules}</p>}
            {item.invalidationRules && <p className="mt-1 text-xs text-rose"><strong className="font-semibold">Invalidation:</strong> {item.invalidationRules}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => toggleItem('market-patterns', item.id, !item.active)} className={secondaryBtn}>{item.active ? 'Pause for AI' : 'Activate for AI'}</button>
              <button type="button" onClick={() => deleteItem('market-patterns', item.id)} className={`${secondaryBtn} text-rose hover:border-rose/60`}>Delete</button>
            </div>
          </article>)}
        </div>}
      </section>
    </div>}
  </div>
}
