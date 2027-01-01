'use client'

import { useEffect, useRef, useState } from 'react'
import type { MarketRecommendationItem, Mt5CatalogItem, Mt5CatalogPage, MyMarket } from './mt5'
import { UseMarketButton, type MarketSwitchGuards, type SwitchMarketRequest } from './use-market'

const card = 'rounded-xl border border-line bg-panel p-4 sm:p-5'
const btn = 'inline-flex min-h-9 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-2.5 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] disabled:cursor-not-allowed disabled:opacity-50'

function buildWarnings(symbol: string, rec?: MarketRecommendationItem, open?: boolean): string[] {
  const warnings: string[] = []
  if (rec) {
    warnings.push(...rec.reasons)
    if (!rec.backtested) {
      warnings.push('Not backtested — the bot cannot start on it (manual demo orders remain allowed within limits).')
    }
  } else {
    if (open === false) warnings.push('Market is closed or its quote is stale.')
    if (symbol !== 'EURUSDm') {
      warnings.push('Not backtested — the bot cannot start on it (manual demo orders remain allowed within limits).')
    }
    warnings.push('Not scanned by Market recommendation yet.')
  }
  return warnings
}

export function MarketSearchBar({
  connected,
  myMarkets,
  activeBotSymbol,
  recommendations,
  switchGuards,
  listMt5Markets,
  onAddMarket,
  onRequestSwitch,
}: {
  connected: boolean
  myMarkets: MyMarket[]
  activeBotSymbol: string | null
  recommendations?: MarketRecommendationItem[]
  switchGuards: MarketSwitchGuards
  listMt5Markets: (params: { search?: string; category?: string; page?: number }, signal?: AbortSignal) => Promise<Mt5CatalogPage>
  onAddMarket: (item: Mt5CatalogItem) => void
  onRequestSwitch: (req: SwitchMarketRequest) => void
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
              <UseMarketButton
                symbol={item.symbol}
                active={isActive}
                guards={switchGuards}
                onRequest={() => {
                  setOpen(false)
                  onRequestSwitch({
                    symbol: item.symbol,
                    description: item.description,
                    category: item.category,
                    fromSearch: !added,
                    backtested: rec?.backtested ?? item.symbol === 'EURUSDm',
                    open: item.open,
                    recommended: rec?.qualifies,
                    warnings: buildWarnings(item.symbol, rec, item.open),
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
  myMarkets,
  selectedSymbol,
  activeBotSymbol,
  openPositionSymbols,
  unavailableSymbols,
  recommendations,
  switchGuards,
  onRemoveMarket,
  onOpenOnTrade,
  onRequestSwitch,
}: {
  myMarkets: MyMarket[]
  selectedSymbol: string
  activeBotSymbol: string | null
  openPositionSymbols: ReadonlySet<string>
  unavailableSymbols: ReadonlySet<string>
  recommendations?: MarketRecommendationItem[]
  switchGuards: MarketSwitchGuards
  onRemoveMarket: (symbol: string) => string | null
  onOpenOnTrade: (symbol: string) => void
  onRequestSwitch: (req: SwitchMarketRequest) => void
}) {
  const [removeNotice, setRemoveNotice] = useState('')
  const recMap = new Map((recommendations ?? []).map((r) => [r.symbol, r]))

  function handleRemove(symbol: string) {
    const reason = onRemoveMarket(symbol)
    setRemoveNotice(reason || '')
  }

  return <section className={card} aria-labelledby="my-markets-title">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 id="my-markets-title" className="text-base font-semibold">My markets <span className="ml-1 text-muted">({myMarkets.length})</span></h2>
        <p className="text-xs text-muted">Shared across the Trade chart, Decision Log, Knowledge Base, and Strategy Chat. Click a market to open it on the Trade page.</p>
      </div>
    </div>
    {removeNotice && <p role="alert" className="mb-3 rounded-lg border border-amber/30 bg-[#32281f] px-3 py-2 text-xs text-amber">{removeNotice}</p>}
    <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
      {myMarkets.map((item) => {
        const isUnavailable = unavailableSymbols.has(item.symbol)
        const isBotMarket = activeBotSymbol === item.symbol
        const hasOpenPos = openPositionSymbols.has(item.symbol)
        const isSelected = selectedSymbol === item.symbol
        const rec = recMap.get(item.symbol)
        return <div key={item.symbol} className={`flex flex-col gap-2.5 rounded-lg border px-3 py-2.5 ${isSelected ? 'border-violet/60 bg-[#241d34]' : 'border-line bg-canvas'}`}>
          <div className="flex items-start justify-between gap-2">
            <button type="button" onClick={() => onOpenOnTrade(item.symbol)} className="min-w-0 flex-1 text-left">
              <span className="flex flex-wrap items-center gap-1.5 font-display text-sm font-bold text-ink">
                {item.symbol}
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
          <div className="flex items-center justify-end border-t border-line/60 pt-2">
            <UseMarketButton
              symbol={item.symbol}
              active={isBotMarket}
              guards={switchGuards}
              unavailable={isUnavailable}
              onRequest={() => onRequestSwitch({
                symbol: item.symbol,
                description: item.description,
                category: item.category,
                backtested: rec?.backtested ?? item.symbol === 'EURUSDm',
                open: rec?.open,
                recommended: rec?.qualifies,
                warnings: buildWarnings(item.symbol, rec, rec?.open),
              })}
            />
          </div>
        </div>
      })}
    </div>
  </section>
}
