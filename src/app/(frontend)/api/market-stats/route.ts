import config from '@payload-config'
import { getPayload } from 'payload'
import { requireAdmin } from '@/lib/api-auth'
import { readMarketStats } from '@/lib/forex-server'
import { isOneOf, scopePairs, scopeTimeframes, statCategories } from '@/lib/knowledge'

const headers = { 'Cache-Control': 'no-store' }

export async function GET() {
  try {
    const payload = await getPayload({ config })
    return Response.json({ stats: await readMarketStats(payload) }, { headers })
  } catch {
    return Response.json({ error: 'Unable to load market statistics.' }, { status: 503, headers })
  }
}

export async function POST(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const body = await request.json() as Record<string, unknown>
    const title = typeof body.title === 'string' ? body.title.trim().slice(0, 160) : ''
    const metricValue = typeof body.metricValue === 'string' ? body.metricValue.trim().slice(0, 160) : ''
    const summary = typeof body.summary === 'string' ? body.summary.trim().slice(0, 2000) : ''
    if (!title || !metricValue || !summary) {
      return Response.json({ error: 'Title, metric value, and summary are required.' }, { status: 400, headers })
    }
    type JsonValue = string | number | boolean | unknown[] | { [k: string]: unknown } | null | undefined
    let dataPoints: JsonValue = undefined
    if (typeof body.dataPoints === 'string' && body.dataPoints.trim()) {
      try {
        dataPoints = JSON.parse(body.dataPoints) as JsonValue
      } catch {
        return Response.json({ error: 'Structured Data (JSON) must be valid JSON.' }, { status: 400, headers })
      }
    } else if (body.dataPoints !== undefined && body.dataPoints !== null) {
      dataPoints = body.dataPoints as JsonValue
    }

    const doc = await payload.create({
      collection: 'market-stats',
      data: {
        title,
        pair: isOneOf(scopePairs, body.pair) ? body.pair : 'ALL',
        category: isOneOf(statCategories, body.category) ? body.category : 'Custom',
        timeframe: isOneOf(scopeTimeframes, body.timeframe) ? body.timeframe : 'ALL',
        metricValue,
        summary,
        dataPoints,
        source: typeof body.source === 'string' && body.source.trim() ? body.source.trim().slice(0, 200) : undefined,
        active: typeof body.active === 'boolean' ? body.active : true,
      },
    })
    return Response.json({ id: String(doc.id), stat: { ...doc, id: String(doc.id) } }, { status: 201, headers })
  } catch {
    return Response.json({ error: 'Unable to save statistic.' }, { status: 500, headers })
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
    await payload.update({ collection: 'market-stats', id, data: { active: body.active } })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to update statistic.' }, { status: 500, headers })
  }
}

export async function DELETE(request: Request) {
  try {
    const auth = await requireAdmin(request)
    if (auth instanceof Response) return auth
    const { payload } = auth
    const id = new URL(request.url).searchParams.get('id')
    if (!id) return Response.json({ error: 'Missing id parameter.' }, { status: 400, headers })
    await payload.delete({ collection: 'market-stats', id })
    return Response.json({ ok: true }, { headers })
  } catch {
    return Response.json({ error: 'Unable to delete statistic.' }, { status: 500, headers })
  }
}
