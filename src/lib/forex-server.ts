import type { Payload } from 'payload'
import { actions, demoSignals, isPair, pairs, type Pair, type Signal } from './forex'
import {
  isOneOf,
  scopePairs,
  scopeTimeframes,
  strategyDirections,
  strategyStatuses,
  type MarketPatternItem,
  type MarketStatItem,
  type TradingStrategyItem,
} from './knowledge'

export async function readSharedSignals(payload: Payload, pair: Pair, limit = 30): Promise<Signal[]> {
  const { docs } = await payload.find({
    collection: 'forex-signals',
    overrideAccess: false,
    depth: 0,
    limit,
    sort: '-observedAt',
    where: { and: [{ shared: { equals: true } }, { pair: { equals: pair } }] },
  })
  return docs.map((doc) => ({
    id: String(doc.id), pair: doc.pair, action: doc.action, reason: doc.reason, confidence: doc.confidence, observedAt: doc.observedAt,
  }))
}

export async function readMarketStats(payload: Payload, activeOnly = false, limit = 100): Promise<MarketStatItem[]> {
  const { docs } = await payload.find({
    collection: 'market-stats',
    depth: 0,
    limit,
    sort: '-updatedAt',
    where: activeOnly ? { active: { equals: true } } : undefined,
  })
  return docs.map((doc) => ({
    id: String(doc.id),
    title: doc.title,
    pair: doc.pair,
    category: doc.category,
    timeframe: doc.timeframe,
    metricValue: doc.metricValue,
    summary: doc.summary,
    dataPoints: doc.dataPoints,
    source: doc.source ?? null,
    active: Boolean(doc.active),
    updatedAt: doc.updatedAt,
  }))
}

export async function readMarketPatterns(payload: Payload, activeOnly = false, limit = 100): Promise<MarketPatternItem[]> {
  const { docs } = await payload.find({
    collection: 'market-patterns',
    depth: 0,
    limit,
    sort: '-updatedAt',
    where: activeOnly ? { active: { equals: true } } : undefined,
  })
  return docs.map((doc) => ({
    id: String(doc.id),
    name: doc.name,
    patternType: doc.patternType,
    bias: doc.bias,
    pairs: doc.pairs,
    timeframe: doc.timeframe,
    howToRead: doc.howToRead,
    entryRules: doc.entryRules ?? null,
    invalidationRules: doc.invalidationRules ?? null,
    confidenceWeight: doc.confidenceWeight,
    active: Boolean(doc.active),
    updatedAt: doc.updatedAt,
  }))
}

export async function readTradingStrategies(payload: Payload, activeOnly = false, limit = 100): Promise<TradingStrategyItem[]> {
  const { docs } = await payload.find({
    collection: 'trading-strategies',
    depth: 0,
    limit,
    sort: '-updatedAt',
    where: activeOnly ? { status: { equals: 'Active' } } : undefined,
  })
  return docs.map((doc) => ({
    id: String(doc.id),
    name: doc.name,
    pair: doc.pair,
    timeframe: doc.timeframe,
    direction: doc.direction,
    status: doc.status,
    rules: doc.rules,
    riskRules: doc.riskRules ?? null,
    conversationNote: doc.conversationNote ?? null,
    updatedAt: doc.updatedAt,
  }))
}

const content = (data: unknown) => ({ content: [{ type: 'text' as const, text: JSON.stringify(data) }] })

export const forexTools = {
  list_markets: {
    description: 'List the currency pairs and decision types supported by TrAIder.',
    annotations: { readOnlyHint: true, openWorldHint: false },
    handler: () => content({ pairs, actions }),
  },
  get_decision_log: {
    description: 'Read shared Forex decisions, rationale and confidence. Select demo explicitly for simulated examples. Does not place trades.',
    annotations: { readOnlyHint: true, openWorldHint: false },
    input: {
      type: 'object' as const,
      properties: {
        pair: { type: 'string' as const, enum: pairs },
        source: { type: 'string' as const, enum: ['shared', 'demo'] },
        limit: { type: 'integer' as const, minimum: 1, maximum: 30 },
      },
      required: ['pair'],
      additionalProperties: false,
    },
    handler: async ({ input, req }: { input: Record<string, unknown>; req: { payload: Payload } }) => {
      const { pair, source = 'shared', limit = 8 } = input
      if (!isPair(pair) || (source !== 'demo' && source !== 'shared') || typeof limit !== 'number' || !Number.isInteger(limit) || limit < 1 || limit > 30) {
        return { ...content({ error: 'Invalid pair, source or limit.' }), isError: true }
      }
      const decisions = source === 'demo' ? demoSignals(pair, Date.now()).slice(0, limit) : await readSharedSignals(req.payload, pair, limit)
      return content({ source, pair, decisions })
    },
  },
  get_market_stats: {
    description: 'Read custom forex trading statistics inserted by the user for AI analysis.',
    annotations: { readOnlyHint: true, openWorldHint: false },
    input: {
      type: 'object' as const,
      properties: {
        pair: { type: 'string' as const, enum: [...scopePairs] },
      },
      additionalProperties: false,
    },
    handler: async ({ input, req }: { input: Record<string, unknown>; req: { payload: Payload } }) => {
      const items = await readMarketStats(req.payload, true)
      const pair = input.pair
      const stats = isOneOf(scopePairs, pair) && pair !== 'ALL'
        ? items.filter((item) => item.pair === 'ALL' || item.pair === pair)
        : items
      return content({ stats })
    },
  },
  get_market_patterns: {
    description: 'Read custom market reading patterns, entry confirmation rules, and invalidation rules inserted by the user.',
    annotations: { readOnlyHint: true, openWorldHint: false },
    input: {
      type: 'object' as const,
      properties: {
        pair: { type: 'string' as const, enum: [...scopePairs] },
      },
      additionalProperties: false,
    },
    handler: async ({ input, req }: { input: Record<string, unknown>; req: { payload: Payload } }) => {
      const items = await readMarketPatterns(req.payload, true)
      const pair = input.pair
      const patterns = isOneOf(scopePairs, pair) && pair !== 'ALL'
        ? items.filter((item) => item.pairs.toUpperCase() === 'ALL' || item.pairs.toUpperCase().includes(pair.toUpperCase()))
        : items
      return content({ patterns })
    },
  },
  get_trading_strategies: {
    description: 'Read active pre-trade strategies saved by the user through the Strategy Chat or admin panel.',
    annotations: { readOnlyHint: true, openWorldHint: false },
    handler: async ({ req }: { req: { payload: Payload } }) => {
      const strategies = await readTradingStrategies(req.payload, true)
      return content({ strategies })
    },
  },
  save_trading_strategy: {
    description: 'Save a pre-trade strategy draft into TrAIder so the user can review and activate it before trading.',
    annotations: { readOnlyHint: false, openWorldHint: false },
    input: {
      type: 'object' as const,
      properties: {
        name: { type: 'string' as const },
        pair: { type: 'string' as const, enum: [...scopePairs] },
        timeframe: { type: 'string' as const, enum: [...scopeTimeframes] },
        direction: { type: 'string' as const, enum: [...strategyDirections] },
        status: { type: 'string' as const, enum: [...strategyStatuses] },
        rules: { type: 'string' as const },
        riskRules: { type: 'string' as const },
      },
      required: ['name', 'rules'],
      additionalProperties: false,
    },
    handler: async ({ input, req }: { input: Record<string, unknown>; req: { payload: Payload } }) => {
      const name = typeof input.name === 'string' ? input.name.trim().slice(0, 160) : ''
      const rules = typeof input.rules === 'string' ? input.rules.trim().slice(0, 4000) : ''
      if (!name || !rules) return { ...content({ error: 'Name and rules are required.' }), isError: true }
      const doc = await req.payload.create({
        collection: 'trading-strategies',
        data: {
          name,
          pair: isOneOf(scopePairs, input.pair) ? input.pair : 'ALL',
          timeframe: isOneOf(scopeTimeframes, input.timeframe) ? input.timeframe : '1H',
          direction: isOneOf(strategyDirections, input.direction) ? input.direction : 'Both',
          status: isOneOf(strategyStatuses, input.status) ? input.status : 'Draft',
          rules,
          riskRules: typeof input.riskRules === 'string' ? input.riskRules.trim().slice(0, 1500) : undefined,
        },
      })
      return content({ saved: true, id: String(doc.id), name: doc.name, status: doc.status })
    },
  },
}
