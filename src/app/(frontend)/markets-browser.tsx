'use client'

import { useCallback, useEffect, useState } from 'react'
import type { Mt5CatalogItem, Mt5CatalogPage, Mt5MarketCategory, MyMarket } from './mt5'

const categories: Mt5MarketCategory[] = ['All', 'Forex', 'Metals', 'Crypto', 'Indices', 'Stocks', 'Other']
const card = 'rounded-xl border border-line bg-panel p-4 sm:p-5'
const btn = 'inline-flex min-h-10 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-3 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] disabled:cursor-not-allowed disabled:opacity-50'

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
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState<Mt5MarketCategory>('All')
  const [page, setPage] = useState(1)
  const [catalog, setCatalog] = useState<Mt5CatalogPage | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<'none' | 'update_bridge' | 'failed'>('none')
  const [removeNotice, setRemoveNotice] = useState('')

  const mySet = new Set(myMarkets.map((m) => m.symbol))

  const load = useCallback(async (signal?: AbortSignal) => {
    if (!connected) return
    setLoading(true)
    setError('none')
    try {
      const next = await listMt5Markets({ search, category, page }, signal)
      if (!signal?.aborted) setCatalog(next)
    } catch (err) {
      if (!signal?.aborted) {
        if (err instanceof Error && err.message === 'UPDATE_BRIDGE_REQUIRED') {
          setError('update_bridge')
        } else {
          setError('failed')
        }
        setCatalog(null)
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [connected, listMt5Markets, search, category, page])

  useEffect(() => {
    if (!connected) {
      setCatalog(null)
      setError('none')
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(() => void load(controller.signal), 200)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [connected, load])

  function handleRemove(symbol: string) {
    const reason = onRemoveMarket(symbol)
    setRemoveNotice(reason || '')
  }

  const startIdx = catalog && catalog.total > 0 ? (catalog.page - 1) * catalog.pageSize + 1 : 0
  const endIdx = catalog ? Math.min(catalog.total, catalog.page * catalog.pageSize) : 0

  return <div className="grid gap-4">
    <section className={card} aria-labelledby="my-markets-title">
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

    <section className={card} aria-labelledby="all-markets-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="all-markets-title" className="text-base font-semibold">All MT5 markets</h2>
          <p className="text-xs text-muted">Browse every symbol your connected MT5 account offers. Adding a market does not change the bot’s trading symbol.</p>
        </div>
        {catalog && <p className="text-xs text-muted">{catalog.total > 0 ? `Showing ${startIdx}–${endIdx} of ${catalog.total} markets` : '0 markets'}</p>}
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Search MT5 markets"
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1) }}
          placeholder='Search symbol or name (e.g. "gold", EURUSDm, BTC)…'
          className="min-h-11 min-w-56 flex-1 rounded-lg border border-line bg-canvas px-3 text-sm text-ink placeholder:text-muted"
        />
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter markets by category">
          {categories.map((cat) => <button
            key={cat}
            type="button"
            aria-pressed={category === cat}
            onClick={() => { setCategory(cat); setPage(1) }}
            className={`min-h-10 rounded-lg border px-2.5 text-xs font-semibold ${category === cat ? 'border-[#ceb3ff] bg-[#e4d3ff] text-[#352055]' : 'border-line bg-canvas text-ink hover:border-violet/60'}`}
          >{cat}</button>)}
        </div>
      </div>

      {!connected && <p className="rounded-lg border border-line bg-canvas px-3 py-4 text-sm text-muted">Connect your MT5 account in MCP Connector to browse broker symbols.</p>}
      {connected && error === 'update_bridge' && <div role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm text-amber">
        <p className="font-semibold">Update your bridge</p>
        <p className="mt-1 text-xs">Your running mt5-bridge.py does not include <code className="font-mono">list_mt5_markets</code> yet. Open MCP Connector to download or update to v2.3.0+.</p>
      </div>}
      {connected && error === 'failed' && <p role="alert" className="rounded-lg border border-rose/30 bg-[#33222d] px-3 py-3 text-sm text-rose">Could not load MT5 markets from the bridge.</p>}

      {connected && error === 'none' && <div className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="All MT5 markets table">
        <table className="w-full min-w-[36rem] text-left text-sm tabular-nums">
          <thead className="border-b border-line text-muted">
            <tr>{['Symbol', 'Name', 'Category', 'Status', 'Action'].map((h) => <th key={h} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{h}</th>)}</tr>
          </thead>
          <tbody>
            {loading && <tr><td colSpan={5} className="py-4 text-muted">Loading MT5 markets…</td></tr>}
            {!loading && catalog && catalog.markets.length === 0 && <tr><td colSpan={5} className="py-4 text-muted">No markets found.</td></tr>}
            {!loading && catalog && catalog.markets.map((item) => {
              const added = mySet.has(item.symbol)
              return <tr key={item.symbol} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 font-semibold whitespace-nowrap">{item.symbol}</td>
                <td className="py-2 pr-3 text-xs text-muted">{item.description}</td>
                <td className="py-2 pr-3 text-xs text-muted">{item.category}</td>
                <td className="py-2 pr-3 text-xs">
                  <span className={`rounded border px-2 py-0.5 font-semibold ${item.open ? 'border-mint/25 bg-[#1a2d29] text-mint' : 'border-line bg-canvas text-muted'}`}>
                    {item.open ? 'Open' : 'Closed'}
                  </span>
                </td>
                <td className="py-2 text-right whitespace-nowrap">
                  <button type="button" className={btn} disabled={added} onClick={() => onAddMarket(item)}>{added ? 'Added' : 'Add'}</button>
                </td>
              </tr>
            })}
          </tbody>
        </table>
      </div>}

      {connected && catalog && catalog.totalPages > 1 && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
        <span className="text-xs text-muted">Page {catalog.page} of {catalog.totalPages}</span>
        <div className="flex gap-2">
          <button type="button" className={btn} disabled={loading || catalog.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</button>
          <button type="button" className={btn} disabled={loading || catalog.page >= catalog.totalPages} onClick={() => setPage((p) => Math.min(catalog.totalPages, p + 1))}>Next</button>
        </div>
      </div>}
    </section>
  </div>
}
