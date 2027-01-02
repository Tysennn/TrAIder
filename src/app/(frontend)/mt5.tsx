'use client'

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import type { Period } from '@/lib/forex'

const endpoint = 'http://127.0.0.1:8765/mcp'
const pairEndpoint = 'http://127.0.0.1:8765/pair'
const tokenStorageKey = 'traider.mt5.bridgeToken'
const savedAccountStorageKey = 'traider.mt5.savedAccount'
const pairTimeoutMs = 70000
const warnings: Record<string, string> = {
  invalid_login: 'Enter the numeric MT5 login shown in your Exness Personal Area.',
  invalid_server: 'Enter the exact Exness MT5 server shown in your Personal Area.',
  terminal_unavailable: 'The bridge could not open MetaTrader 5. Open MT5 on this PC and try again.',
  terminal_offline: 'The MT5 terminal is offline. Sign in to your Exness account in MT5 and check its connection.',
  account_unverified: 'MT5 could not verify this account. It may not exist, or the login or server may be incorrect. Check the details in Exness and sign in through MT5.',
  account_mismatch: 'This login and server were not found in the active MT5 session. Check that the account exists in Exness and sign in to that exact account in MT5.',
  company_mismatch: 'The active MT5 account did not report an Exness company. Sign in to an Exness MT5 account.',
  unsupported_mode: 'MT5 did not report a Demo or Real account. Contest accounts are not supported.',
}

export type Mt5Money = { value: number; digits: number; currency: string }
type Verified = { status: 'verified'; server: string; company: string; loginTail: string; mode: 'demo' | 'real'; equity?: Mt5Money; balance?: Mt5Money }
type SavedAccount = { login: string; server: string; mode: 'demo' | 'real' }
type Connection = { state: 'idle' | 'pairing' | 'checking' | 'connected' | 'warning'; account?: Verified; message?: string; pairingNumber?: string }
type Credentials = { login: string; server: string }
export type Mt5Candle = { time: number; open: number; high: number; low: number; close: number; volume: number }
export type Mt5Market = { symbol: string; digits: number; candles: Mt5Candle[]; bidAsk?: { bid: number; ask: number } | null }
export type Mt5Performance = { currency: string; digits: number; earned: number; highest: number | null; wins: number; closed: number }
type Mt5Overview = { market: Mt5Market | null; performance: Mt5Performance | null }
export type DemoPosition = {
  ticket: number; symbol: string; side: 'Buy' | 'Sell'; volume: number
  openPrice: number; currentPrice: number; sl: number; tp: number
  profit: number; swap: number; time: number; magic: number; managed: boolean
}
export type DemoDealLogEntry = {
  ticket: number; positionId: number; time: number; symbol: string
  event: string; side: 'Buy' | 'Sell'; volume: number; price: number
  profit: number | null; managed: boolean
}
export type DemoEarnings = {
  closedAccount: number; closedBot: number; openTotal: number; currency: string; digits: number
}
export type DemoBotActivityEntry = {
  id: number; time: number; event: string; reason: string; level: 'info' | 'warn' | 'error'
  side?: 'Buy' | 'Sell'; ticket?: number; candleTime?: number
}
export type DemoBotStatus = {
  running: boolean
  lastCandleTime: number | null
  nextCandleTime: number | null
  lastCheckedAt: number | null
  lastError: string | null
  activityLog: DemoBotActivityEntry[]
}
export type DemoRiskPreview = {
  calculatedLot: number
  moneyAtRisk: number
  skipReason: string | null
  newsAllowed: boolean
  newsStatus: string
}
export type StrategyLibraryItem = {
  id: string
  code: string
  name: string
  timeframe: string
  direction: string
  rules: string
  riskRules: string
  label: string
}
export type DemoTrialStatus = {
  active: boolean
  label?: string
  startedAt?: number
  trades?: number
  netResult?: number
}
export type DemoTradingState = {
  tradingEnabled: boolean; blocked: boolean; symbol: string; backtested: boolean; lotSize: number; magic: number
  activeStrategy?: string; activeStrategyName?: string; activeVerdict?: BacktestVerdict; demoTrial?: DemoTrialStatus
  strategyLibrary?: StrategyLibraryItem[]
  haltedByDrawdown: boolean; peakEquity: number; peakDrawdownPct: number
  positions: DemoPosition[]; botOpenPositions: number; tradesToday: number
  dailyStartEquity: number; dailyLossPct: number
  limits: {
    maxOpenPositions: number; maxTradesPerDay: number; maxDailyLossPct: number
    maxPeakDrawdownPct: number; maxRiskPerTradePct: number; maxSpreadPoints: number; maxLotSize: number
  }
  risk: DemoRiskPreview
  quote: { symbol: string; digits: number; bid: number; ask: number } | null
  earnings: DemoEarnings
  closedCandles: Mt5Candle[]
  decisionLog: DemoDealLogEntry[]
  bot: DemoBotStatus
  equity?: Mt5Money
  balance?: Mt5Money
  mode: 'demo' | 'real'
}
export type MarketRecommendationItem = {
  symbol: string
  active: boolean
  backtested: boolean
  qualifies: boolean
  open: boolean
  quoteFresh: boolean
  h1Fresh: boolean
  h4Fresh: boolean
  spreadPoints: number | null
  spreadPctOfStop: number | null
  minLot: number
  minLotRisk: number | null
  maxRisk: number
  withinRisk: boolean
  newsAllowed: boolean
  newsStatus: string
  currencies: string[]
  reasons: string[]
}
export type Mt5MarketCategory = 'All' | 'Forex' | 'Metals' | 'Crypto' | 'Indices' | 'Stocks' | 'Other'
export type Mt5CatalogItem = {
  symbol: string
  description: string
  category: Exclude<Mt5MarketCategory, 'All'>
  tradeAllowed: boolean
  open: boolean
}
export type Mt5CatalogPage = {
  markets: Mt5CatalogItem[]
  total: number
  page: number
  pageSize: number
  totalPages: number
  categories: Mt5MarketCategory[]
}
export type MyMarket = {
  symbol: string
  description?: string
  category?: Exclude<Mt5MarketCategory, 'All'>
}
export type MarketRecommendations = {
  activeSymbol: string
  recommended: MarketRecommendationItem[]
  rejected: MarketRecommendationItem[]
  markets: MarketRecommendationItem[]
  skippedUnoffered: string[]
  summary: string
  equity: number
  maxRiskMoney: number
  checkedAt: number
}
export type DemoActionResult = { status: string; message?: string; retcode?: number; order?: number; deal?: number; ticket?: number; blocked?: boolean; running?: boolean; haltedByDrawdown?: boolean; symbol?: string; backtested?: boolean }
export type BacktestSegmentSummary = {
  label: string
  start: string
  end: string
  startEquity: number
  endEquity: number
  trades: number
  wins: number
  losses: number
  winRatePct: number
  profitFactor: number | null
  profitFactorInfinite: boolean
  netAbs: number
  netPct: number
  maxDdAbs: number
  maxDdPct: number
  skipped: number
  skippedRisk: number
  skippedSpread: number
  skippedDailyLoss: number
  skippedDailyTrades: number
  skippedPeakDd: number
  haltedByDd: boolean
  totalSwap: number
  totalCommission: number
}
export type TimeframeCoverage = {
  timeframe: 'M15' | 'H1' | 'H4'
  barCount: number
  minRequired: number
  firstDate: string | null
  lastDate: string | null
  spanDays: number
  sufficient: boolean
  issue: string | null
  fix: string | null
}
export type BacktestVerdict = 'GREAT' | 'GOOD' | 'FAILED'
export type WalkForwardSummary = {
  periods: { period: number; trades: number; netAbs: number; profitable: boolean }[]
  profitablePeriods: number
  activePeriods: number
  totalPeriods: number
  majorityProfitable: boolean
}
export type StressTestSummary = {
  costMultiplier: number
  netAbs: number | null
  profitable: boolean
}
export type ConfidenceInterval95 = {
  count: number
  mean: number
  std: number
  low: number
  high: number
  aboveZero: boolean
}
export type BacktestQueue = {
  status: 'idle' | 'running' | 'paused' | 'completed' | 'canceled'
  total: number
  completedCount: number
  pendingCount: number
  errorCount: number
  errors: Record<string, string>
  researchEquity: number | null
  updatedAt: number
}
export type BacktestSummary = {
  marketsTested: number
  strategiesTested: number
  greatStrategies?: number
  goodStrategies: number
  warning: string
}
export type BacktestResult = {
  symbol: string
  strategyId?: string
  strategyName?: string
  status: string
  verdict?: BacktestVerdict
  notEnoughData?: boolean
  passed: boolean
  validPass?: boolean
  expired?: boolean
  configChanged?: boolean
  isResearch?: boolean
  researchEquity?: number | null
  selectedFromOlderId?: string | null
  recommendedStrategyId?: string | null
  summary?: string
  strategies?: Record<string, BacktestResult>
  walkForward?: WalkForwardSummary | null
  stressTest?: StressTestSummary | null
  confidence95?: ConfidenceInterval95 | null
  usedM1?: boolean
  dataCoverage?: Partial<Record<'M15' | 'H1' | 'H4', TimeframeCoverage>>
  terminalMaxBars?: number | null
  dataIssues?: string[]
  reasons: string[]
  older: BacktestSegmentSummary | null
  newer: BacktestSegmentSummary | null
  equity: number
  h1Bars: number
  h4Bars: number
  m15Bars?: number
  testedAt: number
  expiresAt: number
  configHash: string
  note?: string
}
export type BacktestJob = {
  jobId?: string
  symbol: string | null
  status: 'idle' | 'running' | 'completed' | 'canceled' | 'failed'
  progress: number
  stage: string
  startedAt?: number
  finishedAt?: number | null
  error?: string | null
  result?: BacktestResult | null
}
export type BacktestStatusResponse = {
  job: BacktestJob
  queue?: BacktestQueue
  results: Record<string, BacktestResult>
  researchResults?: Record<string, BacktestResult>
  summary?: BacktestSummary
  strategyLibrary?: StrategyLibraryItem[]
}
export type BridgeUpdateStatus = {
  state: 'unknown' | 'checking' | 'up_to_date' | 'outdated' | 'legacy' | 'updating' | 'error'
  runningVersion?: string
  runningHash?: string
  latestHash?: string
  message?: string
}

async function fetchLatestBridgeHash(): Promise<string> {
  const response = await fetch('/mt5-bridge.py', { cache: 'no-store' })
  if (!response.ok) throw new Error('Could not check latest mt5-bridge.py on this website.')
  const text = (await response.text()).replace(/\r\n/g, '\n')
  const encoded = new TextEncoder().encode(text)
  const digest = await crypto.subtle.digest('SHA-256', encoded)
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}
const unavailable = 'The local bridge could not be reached. Open Pipline in its own browser tab on the MT5 PC, confirm the website origin, and allow local network access if prompted.'

class UnauthorizedError extends Error {
  constructor() {
    super('This browser is no longer paired with the bridge. Approve it in the bridge window and try again.')
    this.name = 'UnauthorizedError'
  }
}

function readStoredToken(): string | null {
  try {
    const value = window.localStorage.getItem(tokenStorageKey)
    return value && value.length > 0 ? value : null
  } catch {
    return null
  }
}

function writeStoredToken(token: string) {
  try {
    window.localStorage.setItem(tokenStorageKey, token)
  } catch {
    // Keep working in memory when storage is unavailable.
  }
}

function removeStoredToken() {
  try {
    window.localStorage.removeItem(tokenStorageKey)
  } catch {
    // Ignore storage removal errors.
  }
}

function isSavedAccount(value: unknown): value is SavedAccount {
  if (!value || typeof value !== 'object') return false
  const candidate = value as Partial<SavedAccount>
  return typeof candidate.login === 'string' && /^[1-9][0-9]{0,18}$/.test(candidate.login)
    && typeof candidate.server === 'string' && /^exness[-a-z0-9. ]{1,63}$/i.test(candidate.server)
    && (candidate.mode === 'demo' || candidate.mode === 'real')
}

function readSavedAccount(): SavedAccount | null {
  try {
    const raw = window.localStorage.getItem(savedAccountStorageKey)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    return isSavedAccount(parsed)
      ? { login: parsed.login, server: parsed.server, mode: parsed.mode }
      : null
  } catch {
    return null
  }
}

function writeSavedAccount(account: SavedAccount) {
  try {
    window.localStorage.setItem(
      savedAccountStorageKey,
      JSON.stringify({ login: account.login, server: account.server, mode: account.mode }),
    )
  } catch {
    // Keep working in memory when storage is unavailable.
  }
}

function removeSavedAccount() {
  try {
    window.localStorage.removeItem(savedAccountStorageKey)
  } catch {
    // Ignore storage removal errors.
  }
}

function generatePairingNumber(): string {
  const value = new Uint32Array(1)
  crypto.getRandomValues(value)
  return String(value[0] % 10000).padStart(4, '0')
}

async function requestPairing(number: string, signal: AbortSignal): Promise<string> {
  let response: Response
  try {
    response = await fetch(pairEndpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ number }),
      cache: 'no-store', credentials: 'omit', redirect: 'error', signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new Error('Pairing timed out. Start again and approve the number in the bridge window.')
    }
    throw new Error(unavailable)
  }
  if (response.status === 403) throw new Error('Pairing was denied in the bridge window. Try again when ready to approve.')
  if (response.status === 408) throw new Error('Pairing request expired in the bridge window. Try again.')
  if (response.status === 409) throw new Error('Another pairing request is already waiting in the bridge window. Finish or wait for it to expire, then try again.')
  if (response.status === 429) throw new Error('Too many pairing requests. Wait a few seconds and try again.')
  if (!response.ok) throw new Error('The MT5 bridge did not accept the pairing request. Restart the bridge with the correct website origin and try again.')
  const data = await response.json() as { token?: unknown }
  if (typeof data.token !== 'string' || !data.token) throw new Error('The MT5 bridge did not return a valid pairing token.')
  return data.token
}

type Rpc = { result?: unknown; error?: unknown }
async function rpc(method: string, params: object, token: string, signal: AbortSignal, protocol?: string) {
  const notification = method.startsWith('notifications/')
  let response: Response
  try {
    response = await fetch(endpoint, {
      method: 'POST',
      headers: { Accept: 'application/json, text/event-stream', 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(protocol ? { 'MCP-Protocol-Version': protocol } : {}) },
      body: JSON.stringify({ jsonrpc: '2.0', ...(!notification ? { id: 1 } : {}), method, params }),
      cache: 'no-store', credentials: 'omit', redirect: 'error', signal,
    })
  } catch {
    throw new Error(unavailable)
  }
  if (response.status === 401) throw new UnauthorizedError()
  if (!response.ok) throw new Error('The MT5 bridge did not accept the MCP request. Restart the bridge with the correct website origin and try again.')
  if (notification) return
  const data = await response.json() as Rpc
  if (data.error || !data.result) throw new Error('The MT5 bridge did not return a valid MCP result.')
  return data.result
}

async function callTool(name: string, args: object, token: string, signal: AbortSignal, protocol: string) {
  const result = await rpc('tools/call', { name, arguments: args }, token, signal, protocol) as {
    isError?: boolean; structuredContent?: unknown; content?: { type: string; text?: string }[]
  }
  if (result.isError) throw new Error('The MT5 bridge could not complete this request. Make sure you are running the latest bridge download.')
  const text = result.content?.find((item) => item.type === 'text')?.text
  const payload = result.structuredContent ?? (text ? JSON.parse(text) : null)
  return payload && typeof payload === 'object' && 'result' in payload ? payload.result : payload
}

function verified(value: unknown): value is Verified {
  if (!value || typeof value !== 'object') return false
  const a = value as Partial<Verified>
  return a.status === 'verified' && (a.mode === 'demo' || a.mode === 'real')
    && typeof a.company === 'string' && /^exness/i.test(a.company) && a.company.length <= 128
    && typeof a.server === 'string' && /^exness[-a-z0-9. ]{1,63}$/i.test(a.server)
    && typeof a.loginTail === 'string' && /^[0-9]{1,4}$/.test(a.loginTail)
    && [a.equity, a.balance].every((amount) => amount === undefined || (amount !== null && Number.isFinite(amount.value)
      && Number.isInteger(amount.digits) && amount.digits >= 0 && amount.digits <= 8
      && typeof amount.currency === 'string' && amount.currency.length <= 16))
}

export function useMt5Connection() {
  const [connection, setConnection] = useState<Connection>({ state: 'idle' })
  const [paired, setPaired] = useState(false)
  const [savedAccount, setSavedAccount] = useState<SavedAccount | null>(null)
  const [bridgeStatus, setBridgeStatus] = useState<BridgeUpdateStatus>({ state: 'unknown' })
  const tokenRef = useRef<string | null>(null)
  const controller = useRef<AbortController | null>(null)
  const session = useRef<(Credentials & { token: string; protocol: string; signal: AbortSignal }) | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(() => {
    const stored = readStoredToken()
    if (stored) {
      tokenRef.current = stored
      setPaired(true)
    }
    const storedAccount = readSavedAccount()
    if (storedAccount) setSavedAccount(storedAccount)
  }, [])

  function stop() {
    controller.current?.abort()
    controller.current = null
    session.current = null
    clearTimeout(timer.current)
  }
  useEffect(() => stop, [])

  function saveToken(token: string) {
    tokenRef.current = token
    writeStoredToken(token)
    setPaired(true)
  }

  function clearToken() {
    tokenRef.current = null
    removeStoredToken()
    setPaired(false)
  }

  async function pairAndConnect(creds: Credentials, active: AbortController) {
    const pairingNumber = generatePairingNumber()
    setConnection({ state: 'pairing', pairingNumber })
    const pairSignal = AbortSignal.any([active.signal, AbortSignal.timeout(pairTimeoutMs)])
    const newToken = await requestPairing(pairingNumber, pairSignal)
    if (active.signal.aborted) return
    saveToken(newToken)
    await establish(creds, newToken, active, false)
  }

  async function establish({ login, server }: Credentials, token: string, active: AbortController, allowPairOnUnauthorized: boolean) {
    setConnection({ state: 'checking' })
    const requestSignal = () => AbortSignal.any([active.signal, AbortSignal.timeout(12000)])
    try {
      const init = await rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'Pipline Terminal', version: '1.0.0' } }, token, requestSignal()) as { protocolVersion?: string; capabilities?: { tools?: object } }
      const protocol = init.protocolVersion ?? ''
      if (!/^\d{4}-\d{2}-\d{2}$/.test(protocol) || !init.capabilities?.tools) throw new Error('The bridge did not advertise MCP account tools.')
      await rpc('notifications/initialized', {}, token, requestSignal(), protocol)

      async function check() {
        try {
          const account = await callTool('verify_mt5_account', { login, server }, token, requestSignal(), protocol)
          if (active.signal.aborted) return
          if (!verified(account) || account.loginTail !== login.slice(-4) || account.server.toLowerCase() !== server.toLowerCase()) {
            const status = account && typeof account === 'object' && 'status' in account ? account.status : null
            throw new Error(typeof status === 'string' && Object.hasOwn(warnings, status) ? warnings[status] : 'MT5 could not verify this login and server.')
          }
          session.current = { login, server, token, protocol, signal: active.signal }
          const nextSaved: SavedAccount = { login, server, mode: account.mode }
          writeSavedAccount(nextSaved)
          setSavedAccount(nextSaved)
          setConnection({ state: 'connected', account })
          timer.current = setTimeout(() => void check(), 10000)
        } catch (error) {
          if (active.signal.aborted) return
          if (error instanceof UnauthorizedError) {
            clearToken()
            if (allowPairOnUnauthorized) {
              await pairAndConnect({ login, server }, active)
              return
            }
          }
          stop()
          setConnection({ state: 'warning', message: error instanceof SyntaxError ? 'The bridge returned an unreadable account response.' : error instanceof Error ? error.message : unavailable })
        }
      }
      await check()
    } catch (error) {
      if (active.signal.aborted) return
      if (error instanceof UnauthorizedError) {
        clearToken()
        if (allowPairOnUnauthorized) {
          await pairAndConnect({ login, server }, active)
          return
        }
      }
      throw error
    }
  }

  async function connect({ login, server }: Credentials) {
    stop()
    const active = new AbortController()
    controller.current = active
    try {
      const token = tokenRef.current ?? readStoredToken()
      if (token) {
        tokenRef.current = token
        setPaired(true)
        await establish({ login, server }, token, active, true)
      } else {
        await pairAndConnect({ login, server }, active)
      }
    } catch (error) {
      if (!active.signal.aborted) {
        stop()
        setConnection({ state: 'warning', message: error instanceof Error ? error.message : unavailable })
      }
    }
  }

  const readOverview = useCallback(async (pair: string, period: Period, signal: AbortSignal): Promise<Mt5Overview> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account to load market data.')
    const { login, server, token, protocol } = active
    let result: unknown
    try {
      result = await callTool('get_mt5_overview', { login, server, pair, period }, token, AbortSignal.any([signal, active.signal, AbortSignal.timeout(18000)]), protocol)
    } catch (error) {
      if (error instanceof UnauthorizedError) {
        clearToken()
        stop()
        setConnection({ state: 'warning', message: error.message })
      }
      throw error
    }
    if (!verified(result) || result.loginTail !== login.slice(-4) || result.server.toLowerCase() !== server.toLowerCase()) {
      throw new Error('MT5 could not verify the account for this overview. Check the connector and try again.')
    }
    const { market, performance } = result as Verified & Partial<Mt5Overview>
    if (market === undefined || performance === undefined) throw new Error('Download and restart the latest MT5 bridge to load the overview.')
    if (market && (typeof market.symbol !== 'string' || !Number.isInteger(market.digits) || market.digits < 0 || market.digits > 12 ||
      !Array.isArray(market.candles) || market.candles.length > 53 || market.candles.some((bar) => !bar || ![bar.time, bar.open, bar.high, bar.low, bar.close, bar.volume].every(Number.isFinite) || bar.time <= 0 || bar.time > 8640000000000 || bar.high < bar.low))) {
      throw new Error('MT5 returned invalid market bars.')
    }
    if (market?.bidAsk != null && (!Number.isFinite(market.bidAsk.bid) || !Number.isFinite(market.bidAsk.ask)
      || market.bidAsk.bid <= 0 || market.bidAsk.ask < market.bidAsk.bid)) throw new Error('MT5 returned an invalid bid/ask quote.')
    if (performance && (typeof performance.currency !== 'string' || !Number.isInteger(performance.digits) ||
      performance.digits < 0 || performance.digits > 8 || !Number.isFinite(performance.earned) ||
      (performance.highest !== null && !Number.isFinite(performance.highest)) ||
      !Number.isInteger(performance.wins) || !Number.isInteger(performance.closed) ||
      performance.wins < 0 || performance.closed < performance.wins)) throw new Error('MT5 returned invalid trade totals.')
    return { market, performance }
  }, [])

  const readDemoState = useCallback(async (signal: AbortSignal): Promise<DemoTradingState> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account to load demo trading state.')
    const { login, server, token, protocol } = active
    let result: unknown
    try {
      result = await callTool('get_demo_trading_state', { login, server }, token, AbortSignal.any([signal, active.signal, AbortSignal.timeout(12000)]), protocol)
    } catch (error) {
      if (error instanceof UnauthorizedError) {
        clearToken()
        stop()
        setConnection({ state: 'warning', message: error.message })
      }
      throw error
    }
    if (!verified(result) || result.loginTail !== login.slice(-4) || result.server.toLowerCase() !== server.toLowerCase()) {
      throw new Error('MT5 could not verify the account for demo trading state.')
    }
    const raw = result as Verified & Partial<DemoTradingState>
    if (!Array.isArray(raw.positions) || !raw.earnings || !Array.isArray(raw.decisionLog) || !Array.isArray(raw.closedCandles)) {
      throw new Error('Restart the latest MT5 bridge to load live demo trading state.')
    }
    return {
      tradingEnabled: Boolean(raw.tradingEnabled),
      blocked: Boolean(raw.blocked),
      haltedByDrawdown: Boolean(raw.haltedByDrawdown),
      peakEquity: typeof raw.peakEquity === 'number' ? raw.peakEquity : 0,
      peakDrawdownPct: typeof raw.peakDrawdownPct === 'number' ? raw.peakDrawdownPct : 0,
      symbol: typeof raw.symbol === 'string' ? raw.symbol : 'EURUSDm',
      backtested: typeof raw.backtested === 'boolean' ? raw.backtested : (raw.symbol ?? 'EURUSDm') === 'EURUSDm',
      lotSize: typeof raw.lotSize === 'number' ? raw.lotSize : 0,
      magic: typeof raw.magic === 'number' ? raw.magic : 0,
      positions: raw.positions,
      botOpenPositions: typeof raw.botOpenPositions === 'number' ? raw.botOpenPositions : 0,
      tradesToday: typeof raw.tradesToday === 'number' ? raw.tradesToday : 0,
      dailyStartEquity: typeof raw.dailyStartEquity === 'number' ? raw.dailyStartEquity : 0,
      dailyLossPct: typeof raw.dailyLossPct === 'number' ? raw.dailyLossPct : 0,
      limits: raw.limits ?? { maxOpenPositions: 1, maxTradesPerDay: 2, maxDailyLossPct: 3, maxPeakDrawdownPct: 10, maxRiskPerTradePct: 1, maxSpreadPoints: 20, maxLotSize: 0.1 },
      risk: raw.risk ?? { calculatedLot: 0, moneyAtRisk: 0, skipReason: null, newsAllowed: false, newsStatus: 'News data unavailable.' },
      quote: raw.quote ?? null,
      earnings: raw.earnings,
      closedCandles: raw.closedCandles,
      decisionLog: raw.decisionLog,
      bot: raw.bot ?? { running: false, lastCandleTime: null, nextCandleTime: null, lastCheckedAt: null, lastError: null, activityLog: [] },
      equity: raw.equity,
      balance: raw.balance,
      mode: raw.mode,
    }
  }, [])

  const placeDemoOrder = useCallback(async (side: 'Buy' | 'Sell', requestId: string): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account before placing a demo order.')
    const { login, server, token, protocol } = active
    const result = await callTool('place_demo_order', { login, server, side, request_id: requestId }, token, AbortSignal.any([active.signal, AbortSignal.timeout(20000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected order response.' }) as DemoActionResult
  }, [])

  const closeDemoPosition = useCallback(async (ticket: number, requestId: string): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account before closing a demo position.')
    const { login, server, token, protocol } = active
    const result = await callTool('close_demo_position', { login, server, ticket, request_id: requestId }, token, AbortSignal.any([active.signal, AbortSignal.timeout(20000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected close response.' }) as DemoActionResult
  }, [])

  const setDemoOrdersBlocked = useCallback(async (blocked: boolean): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('set_demo_orders_blocked', { login, server, blocked }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected response.' }) as DemoActionResult
  }, [])

  const startDemoBot = useCallback(async (): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account before starting the bot.')
    const { login, server, token, protocol } = active
    const result = await callTool('start_demo_bot', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected start response.' }) as DemoActionResult
  }, [])

  const stopDemoBot = useCallback(async (): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account before stopping the bot.')
    const { login, server, token, protocol } = active
    const result = await callTool('stop_demo_bot', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected stop response.' }) as DemoActionResult
  }, [])

  const resetDrawdownHalt = useCallback(async (): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('reset_demo_drawdown_halt', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected reset response.' }) as DemoActionResult
  }, [])

  const getMarketRecommendations = useCallback(async (symbols?: string[], signal?: AbortSignal): Promise<MarketRecommendations> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const combined = signal
      ? AbortSignal.any([signal, active.signal, AbortSignal.timeout(18000)])
      : AbortSignal.any([active.signal, AbortSignal.timeout(18000)])
    const args: Record<string, unknown> = { login, server }
    if (symbols && symbols.length > 0) args.symbols = symbols.slice(0, 20)
    const result = await callTool('get_market_recommendations', args, token, combined, protocol)
    if (!result || typeof result !== 'object' || !Array.isArray((result as Partial<MarketRecommendations>).markets)) {
      throw new Error('Restart the latest MT5 bridge to load market recommendations.')
    }
    return result as MarketRecommendations
  }, [])

  const listMt5Markets = useCallback(async (
    params: { search?: string; category?: string; page?: number },
    signal?: AbortSignal,
  ): Promise<Mt5CatalogPage> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const combined = signal
      ? AbortSignal.any([signal, active.signal, AbortSignal.timeout(15000)])
      : AbortSignal.any([active.signal, AbortSignal.timeout(15000)])
    const result = await callTool(
      'list_mt5_markets',
      {
        login,
        server,
        search: params.search ?? '',
        category: params.category ?? 'All',
        page: params.page ?? 1,
      },
      token,
      combined,
      protocol,
    )
    if (!result || typeof result !== 'object' || !Array.isArray((result as Partial<Mt5CatalogPage>).markets)) {
      throw new Error('UPDATE_BRIDGE_REQUIRED')
    }
    return result as Mt5CatalogPage
  }, [])

  const setDemoSymbol = useCallback(async (symbol: string): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('set_demo_symbol', { login, server, symbol }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected switch response.' }) as DemoActionResult
  }, [])

  const setDemoStrategy = useCallback(async (strategyId: string): Promise<DemoActionResult & { strategyId?: string; strategyName?: string }> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('set_demo_strategy', { login, server, strategy_id: strategyId }, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected strategy switch response.' }) as DemoActionResult & { strategyId?: string; strategyName?: string }
  }, [])

  const startMarketBacktest = useCallback(async (symbol: string, researchEquity?: number): Promise<DemoActionResult & { jobId?: string }> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const args: Record<string, unknown> = { login, server, symbol }
    if (typeof researchEquity === 'number' && Number.isFinite(researchEquity) && researchEquity > 0) {
      args.research_equity = researchEquity
    }
    const result = await callTool('start_market_backtest', args, token, AbortSignal.any([active.signal, AbortSignal.timeout(12000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected backtest start response.' }) as DemoActionResult & { jobId?: string }
  }, [])

  const startAllMarketsBacktest = useCallback(async (researchEquity?: number): Promise<DemoActionResult & { total?: number; queue?: BacktestQueue }> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const args: Record<string, unknown> = { login, server }
    if (typeof researchEquity === 'number' && Number.isFinite(researchEquity) && researchEquity > 0) {
      args.research_equity = researchEquity
    }
    const result = await callTool('start_all_markets_backtest', args, token, AbortSignal.any([active.signal, AbortSignal.timeout(18000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected queue start response.' }) as DemoActionResult & { total?: number; queue?: BacktestQueue }
  }, [])

  const pauseBacktestQueue = useCallback(async (): Promise<DemoActionResult & { queue?: BacktestQueue }> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('pause_backtest_queue', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(10000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected pause response.' }) as DemoActionResult & { queue?: BacktestQueue }
  }, [])

  const resumeBacktestQueue = useCallback(async (): Promise<DemoActionResult & { queue?: BacktestQueue }> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('resume_backtest_queue', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(10000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected resume response.' }) as DemoActionResult & { queue?: BacktestQueue }
  }, [])

  const getBacktestStatus = useCallback(async (signal?: AbortSignal): Promise<BacktestStatusResponse> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const combined = signal
      ? AbortSignal.any([signal, active.signal, AbortSignal.timeout(10000)])
      : AbortSignal.any([active.signal, AbortSignal.timeout(10000)])
    const result = await callTool('get_backtest_status', { login, server }, token, combined, protocol)
    if (!result || typeof result !== 'object' || !('job' in result)) {
      throw new Error('UPDATE_BRIDGE_REQUIRED')
    }
    return result as BacktestStatusResponse
  }, [])

  const cancelBacktest = useCallback(async (): Promise<DemoActionResult> => {
    const active = session.current
    if (!active) throw new Error('Connect your MT5 account first.')
    const { login, server, token, protocol } = active
    const result = await callTool('cancel_backtest', { login, server }, token, AbortSignal.any([active.signal, AbortSignal.timeout(10000)]), protocol)
    return (result && typeof result === 'object' ? result : { status: 'unknown', message: 'Unexpected cancel response.' }) as DemoActionResult
  }, [])

  const checkBridgeUpdate = useCallback(async () => {
    const active = session.current
    if (!active) return
    setBridgeStatus({ state: 'checking' })
    let latestHash = ''
    try {
      latestHash = await fetchLatestBridgeHash()
    } catch (error) {
      setBridgeStatus({ state: 'error', message: error instanceof Error ? error.message : 'Unable to fetch latest bridge hash.' })
      return
    }
    try {
      const info = await callTool('get_bridge_info', {}, active.token, AbortSignal.any([active.signal, AbortSignal.timeout(8000)]), active.protocol) as {
        version?: string; hash?: string; autoUpdate?: boolean
      } | null
      const runningHash = typeof info?.hash === 'string' ? info.hash : ''
      const runningVersion = typeof info?.version === 'string' ? info.version : undefined
      if (!runningHash || !info?.autoUpdate) {
        setBridgeStatus({ state: 'legacy', latestHash, message: 'Running an older bridge that does not support auto-update yet. Download the latest file once to enable one-click updates.' })
        return
      }
      if (runningHash.toLowerCase() === latestHash.toLowerCase()) {
        setBridgeStatus({ state: 'up_to_date', runningVersion, runningHash, latestHash, message: 'Bridge is up to date.' })
      } else {
        setBridgeStatus({ state: 'outdated', runningVersion, runningHash, latestHash, message: 'A newer mt5-bridge.py is available.' })
      }
    } catch {
      setBridgeStatus({ state: 'legacy', latestHash, message: 'Running an older bridge that does not support auto-update yet. Download the latest file once to enable one-click updates.' })
    }
  }, [])

  const updateBridge = useCallback(async () => {
    const active = session.current
    if (!active) return
    setBridgeStatus((prev) => ({ ...prev, state: 'updating', message: 'Downloading latest mt5-bridge.py and restarting bridge…' }))
    try {
      const res = await callTool('update_bridge', {}, active.token, AbortSignal.any([active.signal, AbortSignal.timeout(30000)]), active.protocol) as {
        status?: string; message?: string; hash?: string
      } | null
      if (res?.status === 'up_to_date') {
        setBridgeStatus((prev) => ({ ...prev, state: 'up_to_date', runningHash: res.hash ?? prev.runningHash, message: res.message ?? 'Bridge is already up to date.' }))
        return
      }
      if (res?.status === 'updated') {
        stop()
        setConnection({ state: 'warning', message: 'Bridge updated and restarting. Wait a few seconds, then click Verify and connect (or Reconnect).' })
        setBridgeStatus({ state: 'up_to_date', latestHash: res.hash, runningHash: res.hash, message: 'Updated successfully. Reconnect once the bridge restarts.' })
        return
      }
      setBridgeStatus((prev) => ({ ...prev, state: 'error', message: res?.message || 'Bridge update failed.' }))
    } catch (error) {
      setBridgeStatus((prev) => ({ ...prev, state: 'error', message: error instanceof Error ? error.message : 'Bridge update failed.' }))
    }
  }, [])

  useEffect(() => {
    if (connection.state === 'connected') {
      void checkBridgeUpdate()
    } else if (connection.state === 'idle') {
      setBridgeStatus({ state: 'unknown' })
    }
  }, [connection.state, checkBridgeUpdate])

  return {
    connection,
    paired,
    savedAccount,
    bridgeStatus,
    connect,
    readOverview,
    readDemoState,
    placeDemoOrder,
    closeDemoPosition,
    setDemoOrdersBlocked,
    startDemoBot,
    stopDemoBot,
    resetDrawdownHalt,
    getMarketRecommendations,
    listMt5Markets,
    setDemoSymbol,
    setDemoStrategy,
    startMarketBacktest,
    startAllMarketsBacktest,
    pauseBacktestQueue,
    resumeBacktestQueue,
    getBacktestStatus,
    cancelBacktest,
    checkBridgeUpdate,
    updateBridge,
    disconnect: () => { stop(); setConnection({ state: 'idle' }) },
    forgetBrowser: () => {
      stop()
      clearToken()
      removeSavedAccount()
      setSavedAccount(null)
      setConnection({ state: 'idle' })
    },
  }
}

export function useMt5Overview(connected: boolean, pair: string, period: Period, read: ReturnType<typeof useMt5Connection>['readOverview']) {
  const [result, setResult] = useState<{ pair: string; period: Period; data?: Mt5Overview; error?: string; updating: boolean } | null>(null)
  useEffect(() => {
    if (!connected) {
      setResult(null)
      return
    }
    setResult((prev) => prev && prev.pair === pair && prev.period === period
      ? { ...prev, updating: true }
      : { pair, period, updating: true })
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function update() {
      setResult((prev) => prev && prev.pair === pair && prev.period === period
        ? { ...prev, updating: true }
        : { pair, period, updating: true })
      try {
        const data = await read(pair, period, controller.signal)
        if (!controller.signal.aborted) setResult({ pair, period, data, updating: false })
      } catch (error) {
        if (!controller.signal.aborted) {
          const message = error instanceof SyntaxError ? 'The bridge returned an unreadable overview.' : error instanceof Error ? error.message : unavailable
          setResult((prev) => prev && prev.pair === pair && prev.period === period && prev.data
            ? { ...prev, error: message, updating: false }
            : { pair, period, error: message, updating: false })
        }
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(() => void update(), 15000)
      }
    }
    void update()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [connected, pair, period, read])

  return connected && result?.pair === pair && result.period === period ? result : null
}

const shell = 'min-w-0 rounded-[18px] border border-line bg-panel p-5 sm:p-6'
const input = 'mt-2 min-h-11 w-full rounded-lg border border-line bg-canvas px-3 text-sm text-ink placeholder:text-muted'
const button = 'inline-flex min-h-11 items-center justify-center rounded-lg border border-line bg-[#232033] px-4 text-sm font-semibold text-ink hover:border-violet/60'

export function Mt5ConnectedCard({ account, openSetup }: { account: Verified; openSetup?: () => void }) {
  return <section className={`${shell} mb-4 border-mint/25 bg-[radial-gradient(ellipse_at_top_right,#1c312e_0%,#171621_64%)]`} aria-label="Verified MT5 connection">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="flex items-center gap-2 text-sm font-semibold text-mint"><span className="size-2 rounded-full bg-mint"/> MCP connected · MetaTrader 5</p>
        <h2 className="mt-2 font-display text-xl font-bold wrap-break-word">{account.company}</h2>
        <p className="mt-1 text-sm text-muted wrap-break-word">{account.server} · Account ending in {account.loginTail}</p>
      </div>
      <span className={`rounded-md border px-2.5 py-1 text-xs font-bold ${account.mode === 'real' ? 'border-amber/30 bg-[#33291e] text-amber' : 'border-mint/25 bg-[#1a2d29] text-mint'}`}>{account.mode === 'real' ? 'REAL ACCOUNT' : 'DEMO ACCOUNT'}</span>
    </div>
    <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3"><p className="text-sm text-muted">{account.mode === 'demo' ? 'Real accounts are blocked from order execution. Demo orders require --allow-demo-trading on the bridge.' : 'Real account connected: order execution is permanently disabled.'}</p>{openSetup && <button type="button" className={button} onClick={openSetup}>Manage connection</button>}</div>
  </section>
}

export function Mt5Setup({ connection, paired, savedAccount, bridgeStatus, connect, disconnect, forgetBrowser, checkBridgeUpdate, updateBridge }: Omit<ReturnType<typeof useMt5Connection>, 'readOverview' | 'readDemoState' | 'placeDemoOrder' | 'closeDemoPosition' | 'setDemoOrdersBlocked' | 'startDemoBot' | 'stopDemoBot' | 'resetDrawdownHalt' | 'getMarketRecommendations' | 'listMt5Markets' | 'setDemoSymbol' | 'setDemoStrategy' | 'startMarketBacktest' | 'startAllMarketsBacktest' | 'pauseBacktestQueue' | 'resumeBacktestQueue' | 'getBacktestStatus' | 'cancelBacktest'>) {
  const [origin, setOrigin] = useState('')
  const [login, setLogin] = useState('')
  const [server, setServer] = useState('')
  const [copyStatus, setCopyStatus] = useState('')
  useEffect(() => { setOrigin(window.location.origin) }, [])
  const command = `py mt5-bridge.py --origin "${origin}" --allow-demo-trading`
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void connect({ login: login.trim(), server: server.trim() })
  }
  function quickConnect(account: SavedAccount) {
    setLogin(account.login)
    setServer(account.server)
    void connect({ login: account.login, server: account.server })
  }
  const pairing = connection.state === 'pairing'
  const busy = pairing || connection.state === 'checking'
  const canForget = (paired || Boolean(savedAccount)) && !busy

  return <>
    {connection.account && <Mt5ConnectedCard account={connection.account}/>}
    {connection.state === 'connected' && <section className={`${shell} mb-4`} aria-label="Bridge version status">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-ink">Bridge software</h2>
            {bridgeStatus.state === 'up_to_date' && <span className="rounded-md border border-mint/25 bg-[#1a2d29] px-2 py-0.5 text-xs font-bold text-mint">UP TO DATE</span>}
            {(bridgeStatus.state === 'outdated' || bridgeStatus.state === 'legacy') && <span className="rounded-md border border-amber/30 bg-[#32281f] px-2 py-0.5 text-xs font-bold text-amber">UPDATE AVAILABLE</span>}
            {bridgeStatus.state === 'checking' && <span className="rounded-md border border-line bg-[#232033] px-2 py-0.5 text-xs font-semibold text-muted">Checking…</span>}
            {bridgeStatus.state === 'updating' && <span className="rounded-md border border-violet/30 bg-[#29213d] px-2 py-0.5 text-xs font-semibold text-violet">Updating…</span>}
            {bridgeStatus.state === 'error' && <span className="rounded-md border border-rose/30 bg-[#33222d] px-2 py-0.5 text-xs font-bold text-rose">ERROR</span>}
          </div>
          <p className="mt-1 text-sm text-muted">
            {bridgeStatus.message || 'Check whether your running mt5-bridge.py matches the latest version.'}
            {bridgeStatus.runningVersion && <span className="ml-2 font-mono text-xs text-muted">v{bridgeStatus.runningVersion}{bridgeStatus.runningHash ? ` · ${bridgeStatus.runningHash.slice(0, 8)}` : ''}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {bridgeStatus.state === 'outdated' && <button type="button" onClick={() => void updateBridge()} className="min-h-11 rounded-lg bg-[#bc9aff] px-4 text-sm font-bold text-[#201137] hover:bg-[#ceb5ff]">Update bridge automatically</button>}
          {bridgeStatus.state === 'legacy' && <a href="/mt5-bridge.py" download className="inline-flex min-h-11 items-center rounded-lg bg-[#bc9aff] px-4 text-sm font-bold text-[#201137] hover:bg-[#ceb5ff]">Download latest mt5-bridge.py</a>}
          <button type="button" className={button} disabled={bridgeStatus.state === 'checking' || bridgeStatus.state === 'updating'} onClick={() => void checkBridgeUpdate()}>Check for update</button>
        </div>
      </div>
    </section>}
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      <section className={shell}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-display text-xl font-bold">Connect MetaTrader 5</h2>
          <span className="rounded-md border border-violet/25 bg-[#29213d] px-2.5 py-1 text-xs font-bold text-violet">DEMO ONLY</span>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted">Use the login and server in your Exness Personal Area. The bridge checks the active MT5 session, not the account number format alone.</p>
        {savedAccount && connection.state !== 'connected' && <div className="mt-5">
          <p className="mb-2 text-sm font-semibold">Quick access</p>
          <button type="button" disabled={busy} onClick={() => quickConnect(savedAccount)}
            className="flex min-h-11 w-full items-center justify-between gap-3 rounded-lg border border-violet/35 bg-[#241d34] px-4 py-3 text-left hover:border-violet/70 disabled:cursor-wait disabled:opacity-70">
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-ink">{savedAccount.mode === 'real' ? 'Real' : 'Demo'} account ending in {savedAccount.login.slice(-4)}</span>
              <span className="mt-0.5 block text-sm text-muted wrap-break-word">{savedAccount.server}</span>
            </span>
            <span className="shrink-0 text-sm font-semibold text-violet">{busy ? 'Checking…' : 'Reconnect'}</span>
          </button>
        </div>}
        <form className="mt-5 space-y-4" onSubmit={submit}>
          <div className="rounded-lg border border-line bg-[#1d1b29] px-3 py-2.5"><p className="text-sm font-semibold">Broker · Exness</p><p className="mt-1 text-sm text-muted">All Exness entities. The legal company name is read from MT5.</p></div>
          <fieldset disabled={busy || connection.state === 'connected'} className="grid gap-4 disabled:opacity-80">
            <label className="text-sm font-semibold">MT5 login<input value={login} onChange={(e) => setLogin(e.target.value)} className={input} inputMode="numeric" autoComplete="off" pattern="[1-9][0-9]{0,18}" maxLength={19} placeholder="Trading account number" required/></label>
            <label className="text-sm font-semibold">Exness MT5 server<input value={server} onChange={(e) => setServer(e.target.value)} className={input} autoComplete="off" maxLength={64} placeholder="Exact server from Exness" required/></label>
          </fieldset>
          {pairing && connection.pairingNumber && <div role="status" className="rounded-lg border border-violet/35 bg-[#241d34] p-4 text-center">
            <p className="text-sm font-semibold text-violet">Approve in the bridge window</p>
            <p className="mt-2 font-mono text-3xl font-bold tracking-[0.25em] text-ink">{connection.pairingNumber}</p>
            <p className="mt-2 text-sm text-muted">Check that this 4-digit number and website origin match, then type <span className="font-mono text-ink">y</span> and press Enter.</p>
          </div>}
          {connection.message && <p role="alert" className="rounded-lg border border-amber/30 bg-[#32281f] p-3 text-sm leading-relaxed text-amber">{connection.message}</p>}
          <div className="flex flex-wrap gap-2">
            {connection.state !== 'connected' && <button type="submit" disabled={busy} className="min-h-11 rounded-lg bg-[#bc9aff] px-4 text-sm font-bold text-[#201137] hover:bg-[#ceb5ff] disabled:cursor-wait">{pairing ? 'Waiting for approval…' : busy ? 'Verifying with MT5…' : 'Verify and connect'}</button>}
            {(busy || connection.state === 'connected') && <button type="button" onClick={disconnect} className={button}>{busy ? 'Cancel' : 'Disconnect'}</button>}
            {canForget && <button type="button" onClick={forgetBrowser} className={button}>Forget this browser</button>}
          </div>
        </form>
      </section>
      <section className={shell}>
        <h2 className="font-display text-xl font-bold">Set up the Windows bridge</h2>
        <ol className="mt-4 list-decimal space-y-3 pl-5 text-sm leading-relaxed text-muted">
          <li>Open the MT5 desktop app on this Windows PC and sign in to the Exness account you want to verify. Orders are strictly restricted to MT5 DEMO accounts (omit <code className="font-mono text-ink">--allow-demo-trading</code> for read-only mode).</li>
          <li><a className="inline-flex min-h-11 items-center font-semibold text-violet hover:underline" href="/mt5-bridge.py" download>Download the Pipline MT5 bridge</a> and run the following in PowerShell from the download folder with 64-bit Python installed:
            <pre className="mt-2 overflow-x-auto rounded-lg border border-line bg-canvas p-3 text-sm text-ink"><code>{'py -m pip install MetaTrader5 "mcp>=1.12,<2"\n'}{command}</code></pre>
            <button type="button" className={`${button} mt-2`} onClick={async () => { try { await navigator.clipboard.writeText(command); setCopyStatus('Launch command copied.') } catch { setCopyStatus('Select and copy the command above.') } }}>Copy launch command</button>
            <p className="mt-1" role="status">{copyStatus}</p>
          </li>
          <li>Keep the bridge window open. Click Verify and connect, confirm the 4-digit number and website origin in the bridge window, and approve this browser once. Allow local network access if prompted.</li>
        </ol>
        <p className="mt-4 border-t border-line pt-4 text-sm leading-relaxed text-muted">Your MT5 password never enters Pipline. Your MT5 login, server, and account type are remembered in this browser for Quick access (never your password, balance, or equity). Disconnecting keeps the pairing and saved account; use Forget this browser to remove both, or run the bridge with <code className="font-mono text-ink">--reset</code> to revoke pairing.</p>
      </section>
    </div>
  </>
}
