import config from '@payload-config'
import { getPayload } from 'payload'
import { requireAdmin } from '@/lib/api-auth'
import { readTradingStrategies } from '@/lib/forex-server'
import { isOneOf, scopePairs, scopeTimeframes, strategyDirections, strategyStatuses } from '@/lib/knowledge'

const headers = { 'Cache-Control': 'no-store' }

export async function GET() {
  try {
    const payload = await getPayload({ config })
    return Response.json({ strategies: await readTradingStrategies(payload) }, { headers })
  } catch {
    return Response.json({ error: 'Unable to load trading strategies.' }, { status: 503, headers })
  }
}

export async function POST(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const body = await request.json() as Record<string, unknown>
    const name = typeof body.name === 'string' ? body.name.trim().slice(0, 160) : ''
    const rules = typeof body.rules === 'string' ? body.rules.trim().slice(0, 4000) : ''
    if (!name || !rules) {
      return Response.json({ error: 'Strategy name and rules are required.' }, { status: 400, headers })
    }
    const doc = await payload.create({
      collection: 'trading-strategies',
      data: {
        name,
        pair: isOneOf(scopePairs, body.pair) ? body.pair : 'ALL',
        timeframe: isOneOf(scopeTimeframes, body.timeframe) ? body.timeframe : '1H',
        direction: isOneOf(strategyDirections, body.direction) ? body.direction : 'Both',
        status: isOneOf(strategyStatuses, body.status) ? body.status : 'Active',
        rules,
        riskRules: typeof body.riskRules === 'string' && body.riskRules.trim() ? body.riskRules.trim().slice(0, 1500) : undefined,
        conversationNote: typeof body.conversationNote === 'string' && body.conversationNote.trim() ? body.conversationNote.trim().slice(0, 2000) : undefined,
      },
    })
    return Response.json({ id: String(doc.id), strategy: { ...doc, id: String(doc.id) } }, { status: 201, headers })
  } catch {
    return Response.json({ error: 'Unable to save strategy.' }, { status: 500, headers })
  }
}

export async function PATCH(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const body = await request.json() as Record<string, unknown>
    const id = body.id
    if ((typeof id !== 'string' && typeof id !== 'number') || !isOneOf(strategyStatuses, body.status)) {
      return Response.json({ error: 'Valid id and status are required.' }, { status: 400, headers })
    }
    await payload.update({ collection: 'trading-strategies', id, data: { status: body.status } })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to update strategy.' }, { status: 500, headers })
  }
}

export async function DELETE(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const id = new URL(request.url).searchParams.get('id')
    if (!id) return Response.json({ error: 'Missing id parameter.' }, { status: 400, headers })
    await payload.delete({ collection: 'trading-strategies', id })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to delete strategy.' }, { status: 500, headers })
  }
}
