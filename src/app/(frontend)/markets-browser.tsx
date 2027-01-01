'use client'

import { useEffect, useRef, useState } from 'react'
import type { Mt5CatalogItem, Mt5CatalogPage, MyMarket } from './mt5'

const card = 'rounded-xl border border-line bg-panel p-4 sm:p-5'
const btn = 'inline-flex min-h-10 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-3 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] disabled:cursor-not-allowed disabled:opacity-50'

export function MarketSearchBar({
  connected,
  myMarkets,
  listMt5Markets,
  onAddMarket,
}: {
  connected: boolean
  myMarkets: MyMarket[]
  listMt5Markets: (params: { search?: string; category?: string; page?: number }, signal?: AbortSignal) => Promise<Mt5CatalogPage>
  onAddMarket: (item: Mt5CatalogItem) => void
}) {
  const [search, setSearch] = useState('')
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState<Mt5CatalogItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<'none' | 'update_bridge' | 'failed'>('none')
  const wrapperRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const mySet = new Set(myMarkets.map((m) => m.symbol))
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
      className="absolute right-0 left-0 z-20 mt-2 max-h-80 overflow-y-auto rounded-xl border border-line bg-panel p-2 shadow-xl"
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
          return <li key={item.symbol} className="flex items-center justify-between gap-3 px-2 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-display text-sm font-bold text-ink">{item.symbol}</span>
                <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${item.open ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-line bg-canvas text-muted'}`}>
                  {item.open ? 'Open' : 'Closed'}
                </span>
              </div>
              <p className="mt-0.5 truncate text-xs text-muted">{item.description}</p>
            </div>
            <button
              type="button"
              className={`${btn} shrink-0`}
              disabled={added}
              onClick={() => onAddMarket(item)}
            >{added ? 'Added' : 'Add'}</button>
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
  onRemoveMarket,
  onOpenOnTrade,
}: {
  myMarkets: MyMarket[]
  selectedSymbol: string
  activeBotSymbol: string | null
  openPositionSymbols: ReadonlySet<string>
  unavailableSymbols: ReadonlySet<string>
  onRemoveMarket: (symbol: string) => string | null
  onOpenOnTrade: (symbol: string) => void
}) {
  const [removeNotice, setRemoveNotice] = useState('')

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
        return <div key={item.symbol} className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2.5 ${isSelected ? 'border-violet/60 bg-[#241d34]' : 'border-line bg-canvas'}`}>
          <button type="button" onClick={() => onOpenOnTrade(item.symbol)} className="min-w-0 flex-1 text-left">
            <span className="flex flex-wrap items-center gap-1.5 font-display text-sm font-bold text-ink">
              {item.symbol}
              {isUnavailable && <span className="rounded bg-[#33222d] px-1.5 py-0.5 text-[10px] font-bold text-rose">Unavailable</span>}
              {isBotMarket && <span className="rounded bg-[#29213d] px-1.5 py-0.5 text-[10px] font-bold text-violet">BOT</span>}
              {hasOpenPos && <span className="rounded bg-[#32281f] px-1.5 py-0.5 text-[10px] font-bold text-amber">OPEN</span>}
            </span>
            <span className="mt-0.5 block truncate text-xs text-muted">{item.description || item.category || 'MT5 symbol'}</span>
          </button>
          <button type="button" className={btn} onClick={() => handleRemove(item.symbol)} aria-label={`Remove ${item.symbol}`}>Remove</button>
        </div>
      })}
    </div>
  </section>
}

export default function MarketsBrowser({
  connected,
  myMarkets,
  selectedSymbol,
  activeBotSymbol,
  openPositionSymbols,
  unavailableSymbols,
  listMt5Markets,
  onAddMarket,
  onRemoveMarket,
  onOpenOnTrade,
}: {
  connected: boolean
  myMarkets: MyMarket[]
  selectedSymbol: string
  activeBotSymbol: string | null
  openPositionSymbols: ReadonlySet<string>
  unavailableSymbols: ReadonlySet<string>
  listMt5Markets: (params: { search?: string; category?: string; page?: number }, signal?: AbortSignal) => Promise<Mt5CatalogPage>
  onAddMarket: (item: Mt5CatalogItem) => void
  onRemoveMarket: (symbol: string) => string | null
  onOpenOnTrade: (symbol: string) => void
}) {
  return <div className="grid gap-4">
    <MarketSearchBar connected={connected} myMarkets={myMarkets} listMt5Markets={listMt5Markets} onAddMarket={onAddMarket}/>
    <MyMarketsSection
      myMarkets={myMarkets}
      selectedSymbol={selectedSymbol}
      activeBotSymbol={activeBotSymbol}
      openPositionSymbols={openPositionSymbols}
      unavailableSymbols={unavailableSymbols}
      onRemoveMarket={onRemoveMarket}
      onOpenOnTrade={onOpenOnTrade}
    />
  </div>
}
