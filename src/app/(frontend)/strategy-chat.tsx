'use client'

import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  scopePairs,
  scopeTimeframes,
  strategyDirections,
  strategyStatuses,
  type ScopePair,
  type ScopeTimeframe,
  type StrategyDirection,
  type StrategyDraft,
  type StrategyStatus,
  type TradingStrategyItem,
} from '@/lib/knowledge'

type ChatEntry = {
  id: string
  role: 'user' | 'assistant'
  content: string
  draft?: StrategyDraft | null
}

const panel = 'min-w-0 rounded-[18px] border border-line bg-panel'
const field = 'mt-1 block min-h-10 w-full rounded-lg border border-line bg-canvas px-3 py-1.5 text-sm text-ink placeholder:text-muted/60 focus:border-violet'
const primaryBtn = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-workspace-lavender px-4 text-sm font-bold text-workspace-on-lavender hover:bg-workspace-lavender-hover disabled:opacity-60'
const secondaryBtn = 'inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg border border-line bg-[#3c3a37] px-3 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642]'

const starterPrompts = [
  'Create a 15M EUR/USD buy strategy using my saved patterns with 1% risk and 1:2 R:R',
  'Build a conservative 4H trend-following strategy for GBP/USD before London open',
  'Make a sell breakout rule for USD/JPY with strict stop-loss invalidation',
]

export default function StrategyChat({ selectedPair, selectedPeriod, availablePairs }: { selectedPair: ScopePair; selectedPeriod: ScopeTimeframe; availablePairs?: readonly string[] }) {
  const pairOptions = availablePairs && availablePairs.length ? ['ALL', ...availablePairs] : [...scopePairs]
  const [messages, setMessages] = useState<ChatEntry[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content: 'Welcome! Tell me what strategies, rules, or risk limits you want to add before trading. I can read your saved Forex Statistics and Market Patterns, draft a strategy card, and save it for your AI bot.',
    },
  ])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [mode, setMode] = useState<'openai' | 'local' | null>(null)
  const [strategies, setStrategies] = useState<TradingStrategyItem[]>([])
  const [contextCounts, setContextCounts] = useState({ stats: 0, patterns: 0 })
  const [pendingDraft, setPendingDraft] = useState<StrategyDraft | null>(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const listRef = useRef<HTMLDivElement>(null)

  async function refreshData() {
    try {
      const [stratRes, statsRes, patRes] = await Promise.all([
        fetch('/api/trading-strategies', { cache: 'no-store' }),
        fetch('/api/market-stats', { cache: 'no-store' }),
        fetch('/api/market-patterns', { cache: 'no-store' }),
      ])
      if (stratRes.ok) {
        const json = await stratRes.json() as { strategies: TradingStrategyItem[] }
        setStrategies(json.strategies)
      }
      const activeStats = statsRes.ok ? ((await statsRes.json() as { stats: Array<{ active: boolean }> }).stats.filter((s) => s.active).length) : 0
      const activePatterns = patRes.ok ? ((await patRes.json() as { patterns: Array<{ active: boolean }> }).patterns.filter((p) => p.active).length) : 0
      setContextCounts({ stats: activeStats, patterns: activePatterns })
    } catch {
      // Keep UI usable even if initial refresh fails.
    }
  }

  useEffect(() => {
    void refreshData()
  }, [])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  async function sendMessage(text: string) {
    const trimmed = text.trim()
    if (!trimmed || sending) return
    setError('')
    setStatus('')
    const userMsg: ChatEntry = { id: `u-${Date.now()}`, role: 'user', content: trimmed }
    const nextMessages = [...messages, userMsg]
    setMessages(nextMessages)
    setInput('')
    setSending(true)
    try {
      const res = await fetch('/api/strategy-chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pair: selectedPair,
          timeframe: selectedPeriod,
          messages: nextMessages.map(({ role, content }) => ({ role, content })),
        }),
      })
      const json = await res.json() as { reply?: string; draft?: StrategyDraft | null; mode?: 'openai' | 'local'; error?: string }
      if (!res.ok || !json.reply) {
        setError(json.error || 'Could not get a strategy response.')
        return
      }
      if (json.mode) setMode(json.mode)
      setMessages((prev) => [
        ...prev,
        { id: `a-${Date.now()}`, role: 'assistant', content: json.reply!, draft: json.draft ?? null },
      ])
      if (json.draft) setPendingDraft(json.draft)
    } catch {
      setError('Could not reach the strategy assistant.')
    } finally {
      setSending(false)
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    void sendMessage(input)
  }

  async function saveDraft(saveStatus: StrategyStatus) {
    if (!pendingDraft) return
    setError('')
    setStatus('')
    try {
      const res = await fetch('/api/trading-strategies', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...pendingDraft, status: saveStatus }),
      })
      const json = await res.json() as { error?: string }
      if (!res.ok) {
        setError(json.error || 'Could not save strategy.')
        return
      }
      setStatus(`Saved "${pendingDraft.name}" as ${saveStatus}. Your AI bot can now read it before trading.`)
      setPendingDraft(null)
      await refreshData()
    } catch {
      setError('Could not save strategy.')
    }
  }

  async function updateStrategyStatus(id: string, nextStatus: StrategyStatus) {
    setError('')
    const res = await fetch('/api/trading-strategies', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, status: nextStatus }),
    })
    if (!res.ok) {
      setError('Unable to update strategy status.')
      return
    }
    await refreshData()
  }

  async function deleteStrategy(id: string) {
    setError('')
    const res = await fetch(`/api/trading-strategies?id=${encodeURIComponent(id)}`, { method: 'DELETE' })
    if (!res.ok) {
      setError('Unable to delete strategy.')
      return
    }
    await refreshData()
  }

  return <div className="grid gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
    <section className={`${panel} flex min-h-[560px] flex-col p-5`} aria-label="Pre-trade strategy conversation">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
        <div>
          <h2 className="font-display text-xl font-bold">Pre-Trade Strategy Chat</h2>
          <p className="mt-0.5 text-xs text-muted">
            Context loaded: {contextCounts.stats} stats · {contextCounts.patterns} patterns · {strategies.filter((s) => s.status === 'Active').length} active strategies
          </p>
        </div>
        <span className="rounded-md border border-violet/30 bg-[#29223b] px-2.5 py-1 text-xs font-semibold text-violet">
          {mode === 'openai' ? 'AI Connected' : 'Local Strategy Builder'}
        </span>
      </div>

      <div ref={listRef} className="mt-3 flex-1 space-y-3 overflow-y-auto pr-1" style={{ maxHeight: 420 }}>
        {messages.map((msg) => (
          <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
              msg.role === 'user'
                ? 'bg-workspace-lavender font-medium text-workspace-on-lavender'
                : 'border border-line bg-canvas text-ink'
            }`}>
              {msg.content}
            </div>
          </div>
        ))}
        {sending && <p className="text-xs text-muted">Drafting strategy response…</p>}
      </div>

      {pendingDraft && (
        <div className="mt-3 rounded-xl border border-violet/45 bg-[#241d34] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-base font-bold text-violet">Proposed Strategy Draft</h3>
            <button type="button" onClick={() => setPendingDraft(null)} className="text-xs text-muted hover:text-ink">Dismiss</button>
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <label className="block text-xs text-muted">Strategy Name
              <input value={pendingDraft.name} onChange={(e) => setPendingDraft({ ...pendingDraft, name: e.target.value })} className={field}/>
            </label>
            <div className="grid grid-cols-3 gap-2">
              <label className="block text-xs text-muted">Pair
                <select value={pendingDraft.pair} onChange={(e) => setPendingDraft({ ...pendingDraft, pair: e.target.value as ScopePair })} className={field}>
                  {pairOptions.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label className="block text-xs text-muted">TF
                <select value={pendingDraft.timeframe} onChange={(e) => setPendingDraft({ ...pendingDraft, timeframe: e.target.value as ScopeTimeframe })} className={field}>
                  {scopeTimeframes.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label className="block text-xs text-muted">Dir
                <select value={pendingDraft.direction} onChange={(e) => setPendingDraft({ ...pendingDraft, direction: e.target.value as StrategyDirection })} className={field}>
                  {strategyDirections.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
            </div>
          </div>
          <label className="mt-2 block text-xs text-muted">Rules
            <textarea rows={3} value={pendingDraft.rules} onChange={(e) => setPendingDraft({ ...pendingDraft, rules: e.target.value })} className={field}/>
          </label>
          <label className="mt-2 block text-xs text-muted">Risk Management
            <textarea rows={2} value={pendingDraft.riskRules} onChange={(e) => setPendingDraft({ ...pendingDraft, riskRules: e.target.value })} className={field}/>
          </label>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => saveDraft('Active')} className={primaryBtn}>Save &amp; Activate Before Trading</button>
            <button type="button" onClick={() => saveDraft('Draft')} className={secondaryBtn}>Save as Draft</button>
          </div>
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-1.5">
        {starterPrompts.map((prompt) => (
          <button key={prompt} type="button" onClick={() => void sendMessage(prompt)} className="rounded-full border border-line bg-canvas px-3 py-1.5 text-xs text-muted hover:border-violet/60 hover:text-ink">
            {prompt}
          </button>
        ))}
      </div>

      {error && <p role="alert" className="mt-2 text-xs text-rose">{error}</p>}
      {status && <p role="status" className="mt-2 text-xs text-mint">{status}</p>}

      <form onSubmit={handleSubmit} className="mt-3 flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Describe a strategy, pattern rule, or risk limit to add before trading…"
          className="min-h-11 flex-1 rounded-lg border border-line bg-canvas px-3.5 text-sm text-ink placeholder:text-muted/60 focus:border-violet"
        />
        <button type="submit" disabled={sending || !input.trim()} className={primaryBtn}>Send</button>
      </form>
      <p className="mt-2 text-[11px] text-muted">Tip: Set <code>OPENAI_API_KEY</code> in your <code>.env</code> file to switch from the local builder to an LLM-powered strategist.</p>
    </section>

    <section className={`${panel} p-5`} aria-label="Saved pre-trade strategies">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="font-display text-xl font-bold">Saved Strategies</h2>
        <span className="font-mono text-xs text-muted">{strategies.filter((s) => s.status === 'Active').length} active</span>
      </div>
      {!strategies.length ? (
        <p className="rounded-xl border border-line bg-canvas p-4 text-sm text-muted">No strategies saved yet. Chat with the assistant on the left to build and save a pre-trade strategy.</p>
      ) : <div className="space-y-3">
        {strategies.map((item) => <article key={item.id} className="rounded-xl border border-line bg-canvas p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="font-semibold text-ink">{item.name}</h3>
              <p className="mt-1 flex flex-wrap gap-1.5 text-xs">
                <span className="rounded border border-violet/30 bg-[#29223b] px-2 py-0.5 text-violet">{item.pair}</span>
                <span className="rounded border border-line bg-panel px-2 py-0.5 font-mono text-muted">{item.timeframe}</span>
                <span className="rounded border border-line bg-panel px-2 py-0.5 text-ink">{item.direction}</span>
                <span className={`rounded border px-2 py-0.5 font-semibold ${
                  item.status === 'Active' ? 'border-mint/30 bg-[#1a2d29] text-mint'
                    : item.status === 'Paused' ? 'border-amber/30 bg-[#30271f] text-amber'
                    : 'border-line text-muted'
                }`}>{item.status}</span>
              </p>
            </div>
            <select aria-label={`Status for ${item.name}`} value={item.status} onChange={(e) => void updateStrategyStatus(item.id, e.target.value as StrategyStatus)}
              className="min-h-8 rounded-md border border-line bg-panel px-2 text-xs text-ink">
              {strategyStatuses.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <p className="mt-2.5 text-sm leading-relaxed whitespace-pre-wrap text-muted">{item.rules}</p>
          {item.riskRules && <p className="mt-2 text-xs text-amber"><strong className="font-semibold">Risk:</strong> {item.riskRules}</p>}
          <div className="mt-3 flex justify-end">
            <button type="button" onClick={() => void deleteStrategy(item.id)} className={`${secondaryBtn} text-rose hover:border-rose/60`}>Delete</button>
          </div>
        </article>)}
      </div>}
    </section>
  </div>
}
