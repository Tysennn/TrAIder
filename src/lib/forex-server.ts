import type { Payload } from 'payload'
import { actions, demoSignals, isPair, pairs, type Pair, type Signal } from './forex'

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

const content = (data: unknown) => ({ content: [{ type: 'text' as const, text: JSON.stringify(data) }] })

export const forexTools = {
  list_markets: {
    description: 'List the currency pairs and decision types supported by Pipline.',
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
}
