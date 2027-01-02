import { requireLogin } from '@/lib/api-auth'
import { readMarketPatterns, readMarketStats, readTradingStrategies } from '@/lib/forex-server'
import {
  isOneOf,
  scopePairs,
  scopeTimeframes,
  strategyDirections,
  type MarketPatternItem,
  type MarketStatItem,
  type ScopePair,
  type ScopeTimeframe,
  type StrategyDirection,
  type StrategyDraft,
  type TradingStrategyItem,
} from '@/lib/knowledge'

type ChatMessage = { role: 'user' | 'assistant'; content: string }
const headers = { 'Cache-Control': 'no-store' }
const RATE_LIMIT_MAX = 20
const RATE_LIMIT_WINDOW_MS = 60 * 60 * 1000
const MAX_BODY_BYTES = 64 * 1024
const MAX_HISTORY_MESSAGES = 20
const MAX_MESSAGE_CHARS = 2000

async function checkRateLimit(
  payload: Awaited<ReturnType<typeof requireLogin>> extends infer T ? (T extends { payload: infer P } ? P : never) : never,
  userKey: string,
): Promise<{ allowed: boolean; retryAfterSeconds: number; remaining: number }> {
  const now = Date.now()
  const existing = await payload.find({
    collection: 'chat-rate-limits',
    where: { userKey: { equals: userKey } },
    limit: 1,
    overrideAccess: true,
  })
  const doc = existing.docs[0] as { id: string | number; windowStart: number; count: number } | undefined
  if (!doc) {
    await payload.create({
      collection: 'chat-rate-limits',
      data: { userKey, windowStart: now, count: 1 },
      overrideAccess: true,
    })
    return { allowed: true, retryAfterSeconds: 0, remaining: RATE_LIMIT_MAX - 1 }
  }
  const elapsed = now - Number(doc.windowStart)
  if (elapsed >= RATE_LIMIT_WINDOW_MS) {
    await payload.update({
      collection: 'chat-rate-limits',
      id: doc.id,
      data: { windowStart: now, count: 1 },
      overrideAccess: true,
    })
    return { allowed: true, retryAfterSeconds: 0, remaining: RATE_LIMIT_MAX - 1 }
  }
  if (Number(doc.count) >= RATE_LIMIT_MAX) {
    const retryAfterSeconds = Math.max(1, Math.ceil((RATE_LIMIT_WINDOW_MS - elapsed) / 1000))
    return { allowed: false, retryAfterSeconds, remaining: 0 }
  }
  const nextCount = Number(doc.count) + 1
  await payload.update({
    collection: 'chat-rate-limits',
    id: doc.id,
    data: { count: nextCount },
    overrideAccess: true,
  })
  return { allowed: true, retryAfterSeconds: 0, remaining: Math.max(0, RATE_LIMIT_MAX - nextCount) }
}

function detectPair(text: string, fallback: ScopePair): ScopePair {
  const upper = text.toUpperCase()
  for (const pair of scopePairs) {
    if (pair !== 'ALL' && (upper.includes(pair) || upper.includes(pair.replace('/', '')))) return pair
  }
  return fallback
}

function detectTimeframe(text: string, fallback: ScopeTimeframe): ScopeTimeframe {
  const upper = text.toUpperCase()
  for (const tf of ['15M', '1H', '4H', '1D', '1W'] as const) {
    if (new RegExp(`\\b${tf}\\b`).test(upper)) return tf
  }
  return fallback
}

function detectDirection(text: string): StrategyDirection {
  const lower = text.toLowerCase()
  const hasBuy = /\b(buy|long|bullish)\b/.test(lower)
  const hasSell = /\b(sell|short|bearish)\b/.test(lower)
  if (hasBuy && !hasSell) return 'Buy'
  if (hasSell && !hasBuy) return 'Sell'
  return 'Both'
}

function buildLocalReply(
  messages: ChatMessage[],
  pair: ScopePair,
  timeframe: ScopeTimeframe,
  stats: MarketStatItem[],
  patterns: MarketPatternItem[],
  strategies: TradingStrategyItem[],
): { reply: string; draft: StrategyDraft | null } {
  const latest = messages[messages.length - 1]?.content.trim() || ''
  const lower = latest.toLowerCase()
  const detectedPair = detectPair(latest, pair)
  const detectedTf = detectTimeframe(latest, timeframe)
  const direction = detectDirection(latest)
  const riskMatch = latest.match(/(\d+(?:\.\d+)?)\s*%\s*(?:risk|per trade|stop)?/i)
  const rrMatch = latest.match(/1\s*:\s*(\d+(?:\.\d+)?)/)
  const riskPct = riskMatch ? `${riskMatch[1]}%` : '1%'
  const rrRatio = rrMatch ? `1:${rrMatch[1]}` : '1:2'

  const matchedPatterns = patterns.filter(
    (p) => lower.includes(p.name.toLowerCase()) || p.pairs.toUpperCase() === 'ALL' || (detectedPair !== 'ALL' && p.pairs.toUpperCase().includes(detectedPair)),
  )
  const matchedStats = stats.filter(
    (s) => s.pair === 'ALL' || detectedPair === 'ALL' || s.pair === detectedPair,
  )

  const wantsDraft =
    latest.length >= 16 &&
    /(strategy|plan|rule|buy|sell|scalp|swing|breakout|trend|pullback|entry|risk|stop|pattern|save|create|add|use|trade)/i.test(latest)

  if (!wantsDraft) {
    const contextSummary = [
      `I currently have **${stats.length} active statistic(s)**, **${patterns.length} active market pattern(s)**, and **${strategies.length} active strategy(s)** loaded.`,
      'Tell me the pair, timeframe, entry idea, or risk rules you want to apply before trading (for example: *"Create a 15M EUR/USD buy strategy using my saved patterns with 1% risk and 1:2 R:R"*), and I will build a strategy draft you can save.',
    ].join('\n\n')
    return { reply: contextSummary, draft: null }
  }

  const patternLines = matchedPatterns.slice(0, 3).map((p) => `- Pattern: ${p.name} (${p.bias}, ${p.confidenceWeight}% weight) — ${p.howToRead.slice(0, 120)}`)
  const statLines = matchedStats.slice(0, 3).map((s) => `- Stat: ${s.title} = ${s.metricValue}`)

  const rules = [
    `Primary trigger: ${latest}`,
    `Direction bias: ${direction === 'Both' ? 'Allow Buy and Sell setups when confirmed' : `${direction} setups only`}.`,
    `Confirm market structure on ${detectedTf} before entering ${detectedPair === 'ALL' ? 'the selected pair' : detectedPair}.`,
    ...(patternLines.length ? ['Referenced patterns:', ...patternLines] : []),
    ...(statLines.length ? ['Referenced statistics:', ...statLines] : []),
  ].join('\n')

  const riskRules = `Risk per trade: ${riskPct} of equity. Target reward-to-risk: ${rrRatio}. Always place a stop-loss at structure invalidation and pause if daily drawdown exceeds 3%.`

  const draft: StrategyDraft = {
    name: `${detectedPair === 'ALL' ? 'Multi-Pair' : detectedPair} ${detectedTf} ${direction === 'Both' ? 'Pre-Trade' : direction} Strategy`,
    pair: detectedPair,
    timeframe: detectedTf,
    direction,
    rules,
    riskRules,
    conversationNote: latest.slice(0, 1000),
  }

  const reply = [
    `I drafted **${draft.name}** using your instructions${matchedPatterns.length ? `, ${Math.min(matchedPatterns.length, 3)} saved pattern(s)` : ''}${matchedStats.length ? `, and ${Math.min(matchedStats.length, 3)} saved statistic(s)` : ''}.`,
    `Review the draft card below—you can edit any detail before saving it so your AI bot reads it before trading.`,
  ].join('\n\n')

  return { reply, draft }
}

async function callOpenAI(
  apiKey: string,
  messages: ChatMessage[],
  pair: ScopePair,
  timeframe: ScopeTimeframe,
  stats: MarketStatItem[],
  patterns: MarketPatternItem[],
  strategies: TradingStrategyItem[],
): Promise<{ reply: string; draft: StrategyDraft | null } | null> {
  const systemPrompt = [
    'You are the TrAIder pre-trade strategy assistant. Help the user discuss, refine, and add forex trading strategies before trading.',
    `Selected context: pair=${pair}, timeframe=${timeframe}.`,
    `User's active forex statistics:\n${JSON.stringify(stats.slice(0, 20).map((s) => ({ title: s.title, pair: s.pair, category: s.category, metricValue: s.metricValue, summary: s.summary })))}`,
    `User's active market patterns:\n${JSON.stringify(patterns.slice(0, 20).map((p) => ({ name: p.name, type: p.patternType, bias: p.bias, pairs: p.pairs, timeframe: p.timeframe, howToRead: p.howToRead, entryRules: p.entryRules, invalidationRules: p.invalidationRules, weight: p.confidenceWeight })))}`,
    `User's active trading strategies:\n${JSON.stringify(strategies.slice(0, 15).map((s) => ({ name: s.name, pair: s.pair, timeframe: s.timeframe, direction: s.direction, rules: s.rules, riskRules: s.riskRules })))}`,
    'Respond ONLY as JSON matching: {"reply": string, "draft": null | {"name": string, "pair": "ALL"|"EUR/USD"|"GBP/USD"|"USD/JPY"|"AUD/USD", "timeframe": "ALL"|"15M"|"1H"|"4H"|"1D"|"1W", "direction": "Both"|"Buy"|"Sell", "rules": string, "riskRules": string, "conversationNote": string}}.',
    'Include a draft whenever the user asks to create, add, adjust, or confirm a strategy to use before trading.',
  ].join('\n\n')

  const response = await fetch('https://api.openai.com/v1/chat/completions', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      model: process.env.OPENAI_MODEL || 'gpt-4o-mini',
      response_format: { type: 'json_object' },
      messages: [
        { role: 'system', content: systemPrompt },
        ...messages.slice(-12),
      ],
    }),
  })
  if (!response.ok) return null
  const json = await response.json() as { choices?: Array<{ message?: { content?: string } }> }
  const raw = json.choices?.[0]?.message?.content
  if (!raw) return null
  const parsed = JSON.parse(raw) as { reply?: string; draft?: Partial<StrategyDraft> | null }
  if (typeof parsed.reply !== 'string') return null
  const draft = parsed.draft && typeof parsed.draft.name === 'string' && typeof parsed.draft.rules === 'string'
    ? {
        name: parsed.draft.name.slice(0, 160),
        pair: isOneOf(scopePairs, parsed.draft.pair) ? parsed.draft.pair : pair,
        timeframe: isOneOf(scopeTimeframes, parsed.draft.timeframe) ? parsed.draft.timeframe : timeframe,
        direction: isOneOf(strategyDirections, parsed.draft.direction) ? parsed.draft.direction : 'Both',
        rules: parsed.draft.rules.slice(0, 4000),
        riskRules: typeof parsed.draft.riskRules === 'string' ? parsed.draft.riskRules.slice(0, 1500) : '',
        conversationNote: typeof parsed.draft.conversationNote === 'string' ? parsed.draft.conversationNote.slice(0, 2000) : '',
      }
    : null
  return { reply: parsed.reply, draft }
}

export async function POST(request: Request) {
  try {
    const auth = await requireLogin(request)
    if (auth instanceof Response) return auth
    const { payload, userId } = auth

    const rawText = await request.text()
    if (new TextEncoder().encode(rawText).length > MAX_BODY_BYTES) {
      return Response.json({ error: 'Request payload is too large (max 64 KB).' }, { status: 413, headers })
    }

    const limit = await checkRateLimit(payload, userId)
    if (!limit.allowed) {
      return Response.json(
        { error: `Rate limit reached (${RATE_LIMIT_MAX} requests per hour). Try again in ${Math.ceil(limit.retryAfterSeconds / 60)} minute(s).` },
        { status: 429, headers: { ...headers, 'Retry-After': String(limit.retryAfterSeconds) } },
      )
    }

    const body = JSON.parse(rawText) as { messages?: unknown; pair?: unknown; timeframe?: unknown }
    const messages = Array.isArray(body.messages)
      ? body.messages
          .filter((item): item is ChatMessage =>
            Boolean(item && typeof item === 'object' && (item.role === 'user' || item.role === 'assistant') && typeof item.content === 'string'),
          )
          .slice(-MAX_HISTORY_MESSAGES)
          .map((item) => ({ role: item.role, content: item.content.slice(0, MAX_MESSAGE_CHARS) }))
      : []

    if (!messages.length) {
      return Response.json({ error: 'Send a message to start the strategy conversation.' }, { status: 400, headers })
    }

    const pair = isOneOf(scopePairs, body.pair) ? body.pair : 'EUR/USD'
    const timeframe = isOneOf(scopeTimeframes, body.timeframe) ? body.timeframe : '1H'

    const [stats, patterns, strategies] = await Promise.all([
      readMarketStats(payload, true),
      readMarketPatterns(payload, true),
      readTradingStrategies(payload, true),
    ])

    const apiKey = process.env.OPENAI_API_KEY
    if (apiKey) {
      try {
        const aiResult = await callOpenAI(apiKey, messages, pair, timeframe, stats, patterns, strategies)
        if (aiResult) {
          return Response.json({ ...aiResult, mode: 'openai' }, { headers })
        }
      } catch {
        // Fall through to local strategy builder if upstream fails.
      }
    }

    const local = buildLocalReply(messages, pair, timeframe, stats, patterns, strategies)
    return Response.json({ ...local, mode: 'local' }, { headers })
  } catch {
    return Response.json({ error: 'Unable to process strategy conversation right now.' }, { status: 500, headers })
  }
}
