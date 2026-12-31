import config from '@payload-config'
import { getPayload } from 'payload'
import { requireAdmin } from '@/lib/api-auth'
import { readMarketPatterns } from '@/lib/forex-server'
import { isOneOf, patternBiases, patternTypes, scopeTimeframes } from '@/lib/knowledge'

const headers = { 'Cache-Control': 'no-store' }

export async function GET() {
  try {
    const payload = await getPayload({ config })
    return Response.json({ patterns: await readMarketPatterns(payload) }, { headers })
  } catch {
    return Response.json({ error: 'Unable to load market patterns.' }, { status: 503, headers })
  }
}

export async function POST(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const body = await request.json() as Record<string, unknown>
    const name = typeof body.name === 'string' ? body.name.trim().slice(0, 160) : ''
    const howToRead = typeof body.howToRead === 'string' ? body.howToRead.trim().slice(0, 3000) : ''
    if (!name || !howToRead) {
      return Response.json({ error: 'Pattern name and how-to-read guide are required.' }, { status: 400, headers })
    }
    const rawWeight = Number(body.confidenceWeight)
    const confidenceWeight = Number.isFinite(rawWeight) ? Math.max(0, Math.min(100, Math.round(rawWeight))) : 70
    const pairs = typeof body.pairs === 'string' && body.pairs.trim() ? body.pairs.trim().slice(0, 160) : 'ALL'

    const doc = await payload.create({
      collection: 'market-patterns',
      data: {
        name,
        patternType: isOneOf(patternTypes, body.patternType) ? body.patternType : 'Price Action',
        bias: isOneOf(patternBiases, body.bias) ? body.bias : 'Neutral',
        pairs,
        timeframe: isOneOf(scopeTimeframes, body.timeframe) ? body.timeframe : 'ALL',
        howToRead,
        entryRules: typeof body.entryRules === 'string' && body.entryRules.trim() ? body.entryRules.trim().slice(0, 2000) : undefined,
        invalidationRules: typeof body.invalidationRules === 'string' && body.invalidationRules.trim() ? body.invalidationRules.trim().slice(0, 2000) : undefined,
        confidenceWeight,
        active: typeof body.active === 'boolean' ? body.active : true,
      },
    })
    return Response.json({ id: String(doc.id), pattern: { ...doc, id: String(doc.id) } }, { status: 201, headers })
  } catch {
    return Response.json({ error: 'Unable to save pattern.' }, { status: 500, headers })
  }
}

export async function PATCH(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const body = await request.json() as Record<string, unknown>
    const id = body.id
    if ((typeof id !== 'string' && typeof id !== 'number') || typeof body.active !== 'boolean') {
      return Response.json({ error: 'Valid id and active status are required.' }, { status: 400, headers })
    }
    await payload.update({ collection: 'market-patterns', id, data: { active: body.active } })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to update pattern.' }, { status: 500, headers })
  }
}

export async function DELETE(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const id = new URL(request.url).searchParams.get('id')
    if (!id) return Response.json({ error: 'Missing id parameter.' }, { status: 400, headers })
    await payload.delete({ collection: 'market-patterns', id })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to delete pattern.' }, { status: 500, headers })
  }
}
