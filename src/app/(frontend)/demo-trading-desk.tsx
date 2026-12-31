'use client'

import { useEffect, useReducer } from 'react'
import type { Mt5Market, Mt5Money } from './mt5'

type Mode = 'Stopped' | 'Dry run' | 'Demo trading'
type Side = 'Buy' | 'Sell'
type Position = { id: number; side: Side; entry: number; stop: number; target: number }
type LogEntry = { id: number; time: number; event: string; side?: Side; price?: number; result?: string }
type Desk = { tick: number; mode: Mode; blocked: boolean; positions: Position[]; balance: number; nextId: number; nextLogId: number; log: LogEntry[]; notice: string }
type Action =
  | { type: 'tick' | 'ask' | 'disconnect'; at: number }
  | { type: 'mode'; mode: Mode; at: number }
  | { type: 'block'; blocked: boolean; at: number }
  | { type: 'order'; side: Side; at: number }

const maxLogEntries = 50
const symbol = 'EURUSDm'
const lots = 0.01
const sampleBids = [105938, 105946, 105961, 106004, 106035, 106080, 106031, 105974, 105902, 105861, 105824, 105877]
const quote = (tick: number) => sampleBids[tick % sampleBids.length]
const price = (points: number) => (points / 100000).toFixed(5)
const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const formatSignedDollars = (cents: number) => `${cents >= 0 ? '+' : ''}${dollars.format(cents / 100)}`
const formatLogTime = (time: number) => new Date(time).toISOString().slice(11, 19)
const mark = (bid: number, side: Side) => side === 'Buy' ? bid : bid + 6
const profit = (position: Position, exit: number) => (exit - position.entry) * (position.side === 'Buy' ? 1 : -1)
// At 0.01 lots, each sample price point is worth one US cent.
const initial: Desk = { tick: 0, mode: 'Stopped', blocked: false, positions: [], balance: 20000, nextId: 1, nextLogId: 1, log: [], notice: 'Ready. No simulated orders yet.' }

function appendLog(state: Desk, entries: Omit<LogEntry, 'id'>[]): Pick<Desk, 'log' | 'nextLogId'> {
  if (!entries.length) return { log: state.log, nextLogId: state.nextLogId }
  let nextLogId = state.nextLogId
  const added = entries.map((entry) => ({ ...entry, id: nextLogId++ })).reverse()
  return { log: [...added, ...state.log].slice(0, maxLogEntries), nextLogId }
}

function openPosition(state: Desk, side: Side, origin: 'Manual' | 'Bot', at: number): Desk {
  if (state.blocked || state.positions.length >= 5) return state
  const bid = quote(state.tick)
  const entry = side === 'Buy' ? bid + 6 : bid
  const direction = side === 'Buy' ? 1 : -1
  const position = { id: state.nextId, side, entry, stop: entry - direction * 45, target: entry + direction * 60 }
  return {
    ...state,
    ...appendLog(state, [{ time: at, event: `${origin} position opened`, side, price: entry, result: `${lots.toFixed(2)} lots` }]),
    positions: [...state.positions, position],
    nextId: state.nextId + 1,
    notice: `${origin} ${side.toLowerCase()} opened at ${price(entry)} (${lots.toFixed(2)} lots).`,
  }
}

function update(state: Desk, action: Action): Desk {
  switch (action.type) {
    case 'disconnect':
      return state.mode === 'Stopped'
        ? state
        : {
          ...state,
          ...appendLog(state, [{ time: action.at, event: 'Bot stopped (MT5 disconnected)', result: 'Automation off' }]),
          mode: 'Stopped',
          notice: 'The bot stopped when MT5 disconnected. Start it again to resume automation.',
        }
    case 'mode': {
      if (state.blocked && action.mode === 'Demo trading') return state
      const event = action.mode === 'Stopped' ? 'Bot stopped' : `Bot started (${action.mode})`
      const result = action.mode === 'Stopped' ? 'Automation off' : action.mode === 'Dry run' ? 'Signals only' : 'Auto simulated'
      return {
        ...state,
        ...appendLog(state, [{ time: action.at, event, result }]),
        mode: action.mode,
        notice: action.mode === 'Stopped' ? 'Bot stopped. Existing positions still follow their stops and targets.' : `${action.mode} started. ${action.mode === 'Dry run' ? 'Signals only; no automatic positions.' : 'The sample bot can open simulated positions.'}`,
      }
    }
    case 'block':
      return {
        ...state,
        ...appendLog(state, [{ time: action.at, event: action.blocked ? 'Orders blocked' : 'Orders allowed again', result: action.blocked ? 'New orders off' : 'Orders ready' }]),
        blocked: action.blocked,
        mode: action.blocked ? 'Stopped' : state.mode,
        notice: action.blocked ? 'New simulated orders blocked. Existing positions are unchanged.' : 'Simulated orders allowed. Start the bot again to resume automation.',
      }
    case 'order':
      return openPosition(state, action.side, 'Manual', action.at)
    case 'ask': {
      const change = quote(state.tick) - quote(Math.max(0, state.tick - 1))
      return { ...state, notice: `Sample analysis (no AI connected): ${symbol} ${change === 0 ? 'is unchanged' : change > 0 ? 'rose' : 'fell'} on the last simulated tick. ${state.blocked ? 'New orders are blocked.' : 'No order was placed.'}` }
    }
    case 'tick': {
      const tick = state.tick + 1
      const bid = quote(tick)
      const kept: Position[] = []
      const closedEntries: Omit<LogEntry, 'id'>[] = []
      let balanceDelta = 0
      for (const position of state.positions) {
        const exit = mark(bid, position.side)
        const move = profit(position, exit)
        if (move <= -45 || move >= 60) {
          balanceDelta += move
          const reason = move <= -45 ? 'stop' : 'target'
          closedEntries.push({
            time: action.at,
            event: `Position closed (${reason})`,
            side: position.side,
            price: exit,
            result: formatSignedDollars(move),
          })
        } else {
          kept.push(position)
        }
      }
      let next: Desk = {
        ...state,
        ...appendLog(state, closedEntries),
        tick,
        positions: kept,
        balance: state.balance + balanceDelta,
        notice: closedEntries.length
          ? `${closedEntries.length} simulated position${closedEntries.length === 1 ? '' : 's'} closed at a stop or target.`
          : state.notice,
      }
      if (tick % 4 !== 0 || state.mode === 'Stopped') return next
      const side: Side = bid > quote(tick - 1) ? 'Buy' : 'Sell'
      const signalPrice = side === 'Buy' ? bid + 6 : bid
      if (state.mode === 'Dry run') {
        return {
          ...next,
          ...appendLog(next, [{ time: action.at, event: 'Dry-run signal', side, price: signalPrice, result: 'No order' }]),
          notice: `Dry run: sample ${side.toLowerCase()} signal. No order was placed.`,
        }
      }
      next = openPosition(next, side, 'Bot', action.at)
      return next
    }
  }
}

const card = 'rounded-xl border border-line bg-panel p-3.5 sm:p-4'
const control = 'min-h-11 rounded-lg border border-line bg-[#3c3a37] px-3 text-sm font-semibold text-ink hover:bg-[#494642] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'
const positive = 'min-h-11 rounded-lg border border-[#397760] bg-[#225b46] px-3 text-sm font-semibold text-white enabled:hover:bg-[#2c6b54] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'
const danger = 'min-h-11 rounded-lg border border-[#ad6863] bg-[#813d38] px-3 text-sm font-semibold text-white enabled:hover:bg-[#944944] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'

function formatAmount(amount?: Mt5Money) {
  if (!amount) return ''
  const value = new Intl.NumberFormat(undefined, { minimumFractionDigits: amount.digits, maximumFractionDigits: amount.digits }).format(amount.value)
  return `${value} ${amount.currency}`
}

export default function DemoTradingDesk({ connected, market, pair, account, overviewStatus }: {
  connected: boolean
  market?: Mt5Market | null
  pair: string
  account?: { mode: 'demo' | 'real'; equity?: Mt5Money; balance?: Mt5Money }
  overviewStatus?: { updating: boolean; stale: boolean }
}) {
  const [state, dispatch] = useReducer(update, initial)
  useEffect(() => {
    if (!connected) {
      dispatch({ type: 'disconnect', at: Date.now() })
      return
    }
    const timer = window.setInterval(() => dispatch({ type: 'tick', at: Date.now() }), 3000)
    return () => window.clearInterval(timer)
  }, [connected])
  const bid = quote(state.tick)
  const bidAsk = connected ? market?.bidAsk : null
  const accountKind = account?.mode === 'real' ? 'Account' : 'Demo'
  const quoteLabel = connected ? `${market?.symbol ?? pair} bid / ask` : 'Market bid / ask'
  const statusBadge = connected && overviewStatus?.stale
    ? 'Stale'
    : connected && overviewStatus?.updating
      ? 'Updating…'
      : null
  const stats = [
    ['quote', quoteLabel, bidAsk && market ? `${bidAsk.bid.toFixed(market.digits)} / ${bidAsk.ask.toFixed(market.digits)}` : ''],
    ['equity', `${accountKind} equity`, connected ? formatAmount(account?.equity) : ''],
    ['balance', `${accountKind} balance`, connected ? formatAmount(account?.balance) : ''],
    ['bot', 'Bot', connected ? state.mode : ''],
  ]
  const automatic = [
    { label: 'Start dry run', mode: 'Dry run' },
    { label: 'Start demo trading', mode: 'Demo trading' },
    { label: 'Stop bot', mode: 'Stopped' },
  ] as const

  return <section aria-labelledby="demo-desk-title" className="mt-5 grid gap-3">
    <header className="flex flex-wrap items-center justify-between gap-2 text-(--workspace-ink)">
      <div><h2 id="demo-desk-title" className="font-display text-2xl font-bold tracking-tight">Demo Trading Desk</h2>
        <p className="text-sm text-(--workspace-muted)">Quotes and account figures come from MT5 when connected. Bot controls and positions are simulated and reset on reload.</p></div>
      <div className="flex items-center gap-2">
        {statusBadge && <span role="status" className={`rounded-md border px-2 py-1 text-xs font-semibold ${overviewStatus?.stale ? 'border-amber/30 bg-[#32281f] text-amber' : 'border-line bg-[#3c3a37] text-muted'}`}>{statusBadge}</span>}
        <span className="rounded-md border border-[#d4c1f6] bg-[#eae0fc] px-2 py-1 text-xs font-bold text-[#392066]">SIMULATION</span>
      </div>
    </header>
    <dl className={`${card} grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-[1.45fr_1fr_1fr_1fr]`}>
      {stats.map(([key, label, value]) => <div className="min-w-0" key={key}><dt className="text-sm text-muted">{label}</dt><dd className="mt-1 min-h-5 font-mono text-sm font-semibold tabular-nums wrap-anywhere sm:min-h-6 sm:text-base">{value}</dd></div>)}
    </dl>
    {connected && (!account?.balance || (market && market.bidAsk === undefined)) && <p className="text-sm text-(--workspace-muted)">If balance or bid/ask is missing, download and restart the latest bridge from MCP Connector.</p>}
    <div className={`${card} grid gap-4`}>
      <fieldset disabled={!connected}>
        <legend className="mb-2 text-sm font-semibold text-muted">Automatic trading</legend>
        <div className="flex flex-wrap gap-2">
          {automatic.map(({ label, mode }) => <button key={mode} type="button" className={control} disabled={state.mode === mode || (mode === 'Demo trading' && state.blocked)} onClick={() => dispatch({ type: 'mode', mode, at: Date.now() })}>{label}</button>)}
          <button type="button" className={danger} disabled={state.blocked} onClick={() => dispatch({ type: 'block', blocked: true, at: Date.now() })}>Block all new orders</button>
          <button type="button" className={control} disabled={!state.blocked} onClick={() => dispatch({ type: 'block', blocked: false, at: Date.now() })}>Allow orders again</button>
        </div>
      </fieldset>
      <fieldset disabled={!connected}>
        <legend className="mb-2 text-sm font-semibold text-muted">Manual · 0.01 lots</legend>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={control} title="Show a sample analysis; no AI service is connected" onClick={() => dispatch({ type: 'ask', at: Date.now() })}>Ask AI</button>
          {(['Buy', 'Sell'] as const).map((side) => <button key={side} type="button" className={side === 'Buy' ? positive : danger} disabled={state.blocked || state.positions.length >= 5} onClick={() => dispatch({ type: 'order', side, at: Date.now() })}>{side}</button>)}
          {connected && <span className={`text-sm font-semibold ${state.blocked ? 'text-amber' : 'text-muted'}`}>{state.blocked ? 'Orders blocked' : state.positions.length >= 5 ? 'Position limit reached' : 'Simulated orders allowed'}</span>}
        </div>
      </fieldset>
      <p role="status" className="border-t border-line pt-2.5 text-sm text-muted">{connected ? state.notice : 'Connect and verify your MT5 account in MCP Connector to enable the demo controls.'}</p>
    </div>
    <section className={card} aria-labelledby="demo-positions-title">
      <h3 id="demo-positions-title" className="mb-2 text-sm font-semibold">Open positions <span className="ml-1 text-muted">({state.positions.length})</span></h3>
      <div className="min-h-[8.5rem] overflow-x-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="Simulated open positions table">
        <table className="w-full min-w-[28rem] text-left text-sm tabular-nums">
          <thead className="border-b border-line text-muted"><tr>{['Symbol', 'Side', 'Lots', 'Stop', 'Target', 'Profit'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{heading}</th>)}</tr></thead>
          <tbody>
            {!state.positions.length && <tr><td colSpan={6} className="py-3 text-muted">No simulated positions are open.</td></tr>}
            {state.positions.map((position) => {
              const pnl = profit(position, mark(bid, position.side))
              const cells = [symbol, position.side, lots.toFixed(2), price(position.stop), price(position.target)]
              return <tr key={position.id} className="border-b border-line last:border-0">
                {cells.map((value, i) => <td key={i} className="py-2 pr-3">{value}</td>)}
                <td className={`py-2 text-right font-semibold ${pnl < 0 ? 'text-rose' : 'text-mint'}`}>{dollars.format(pnl / 100)}</td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
    </section>
    <section className={card} aria-labelledby="demo-log-title">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 id="demo-log-title" className="text-sm font-semibold">Decision log <span className="ml-1 text-muted">({state.log.length})</span></h3>
        <span className="rounded-md border border-[#d4c1f6] bg-[#eae0fc] px-2 py-0.5 text-xs font-bold text-[#392066]">SIMULATED</span>
      </div>
      <div className="max-h-64 min-h-[6rem] overflow-auto focus-visible:outline-2 focus-visible:outline-violet" tabIndex={0} role="region" aria-label="Simulated trading desk decision log">
        <table className="w-full min-w-[30rem] text-left text-sm tabular-nums">
          <thead className="sticky top-0 border-b border-line bg-panel text-muted">
            <tr>
              {['Time (UTC)', 'Event', 'Side', 'Price', 'Result'].map((heading) => <th key={heading} scope="col" className="py-2 pr-3 font-medium last:pr-0 last:text-right">{heading}</th>)}
            </tr>
          </thead>
          <tbody>
            {!state.log.length && <tr><td colSpan={5} className="py-3 text-muted">No simulated events logged yet.</td></tr>}
            {state.log.map((entry) => {
              const resultClass = entry.result?.startsWith('+') ? 'text-mint' : entry.result?.startsWith('-') ? 'text-rose' : 'text-muted'
              return <tr key={entry.id} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 font-mono text-muted">{formatLogTime(entry.time)}</td>
                <td className="py-2 pr-3">{entry.event}</td>
                <td className="py-2 pr-3">{entry.side ?? '—'}</td>
                <td className="py-2 pr-3 font-mono">{entry.price !== undefined ? price(entry.price) : '—'}</td>
                <td className={`py-2 text-right font-semibold ${resultClass}`}>{entry.result ?? '—'}</td>
              </tr>
            })}
          </tbody>
        </table>
      </div>
    </section>
  </section>
}
