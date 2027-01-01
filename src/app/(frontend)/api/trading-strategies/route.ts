import config from '@payload-config'
import { getPayload } from 'payload'
import { requireAdmin } from '@/lib/api-auth'
import { readTradingStrategies } from '@/lib/forex-server'
import { isOneOf, scopePairs, scopeTimeframes, strategyDirections, strategyStatuses } from '@/lib/knowledge'

const headers = { 'Cache-Control': 'no-store' }

const builtInStrategies = [
  {
    name: 'Trend Breakout',
    pair: 'ALL' as const,
    timeframe: '1H' as const,
    direction: 'Both' as const,
    status: 'Active' as const,
    rules: 'H4 EMA 50/200 defines trend (buy only above, sell only below). H1 close breaks previous 20-bar high/low. Stop: 1.5 x H1 ATR(14). Target: 2R. Exit on opposite H1 10-bar high/low or Friday 20:00 UTC. Entries: 08:00-17:00 UTC.',
    riskRules: 'Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.',
    conversationNote: 'Unproven until tested. Editing this text does NOT change what the bridge bot executes.',
  },
  {
    name: 'London Range Breakout',
    pair: 'ALL' as const,
    timeframe: '15M' as const,
    direction: 'Both' as const,
    status: 'Active' as const,
    rules: 'Range = 06:00-08:00 UTC on M15. Enter on the first M15 close outside the range during 08:00-11:00 UTC. Stop: opposite side of the range. Target: 1.5R. Close by 17:00 UTC.',
    riskRules: 'Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.',
    conversationNote: 'Unproven until tested. Editing this text does NOT change what the bridge bot executes.',
  },
  {
    name: 'Range Reversion',
    pair: 'ALL' as const,
    timeframe: '15M' as const,
    direction: 'Both' as const,
    status: 'Active' as const,
    rules: 'M15 only when ADX(14) < 20. Buy on close below Bollinger(20,2) with RSI(14) < 30; sell on close above Bollinger(20,2) with RSI(14) > 70. Stop: 1.5 x M15 ATR(14). Exit at middle band (SMA 20). Entries: 08:00-16:00 UTC, close by 17:00 UTC.',
    riskRules: 'Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.',
    conversationNote: 'Unproven until tested. Editing this text does NOT change what the bridge bot executes.',
  },
  {
    name: 'Trend Pullback',
    pair: 'ALL' as const,
    timeframe: '15M' as const,
    direction: 'Both' as const,
    status: 'Active' as const,
    rules: 'H1 EMA 50/200 sets direction. On M15 enter when price pulls back to EMA 20 and closes back in that direction. Stop: 1.5 x M15 ATR(14). Target: 1.5R. Entries: 08:00-16:00 UTC, close by 17:00 UTC.',
    riskRules: 'Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.',
    conversationNote: 'Unproven until tested. Editing this text does NOT change what the bridge bot executes.',
  },
]

export async function GET() {
  try {
    const payload = await getPayload({ config })
    let strategies = await readTradingStrategies(payload)
    const existingNames = new Set(strategies.map((s) => s.name.trim().toLowerCase()))
    let seeded = false
    for (const def of builtInStrategies) {
      if (!existingNames.has(def.name.toLowerCase())) {
        await payload.create({ collection: 'trading-strategies', data: def })
        existingNames.add(def.name.toLowerCase())
        seeded = true
      }
    }
    if (seeded) {
      strategies = await readTradingStrategies(payload)
    }
    return Response.json({ strategies }, { headers })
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
