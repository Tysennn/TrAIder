import config from '@payload-config'
import { getPayload } from 'payload'
import { isPair } from '@/lib/forex'
import { readSharedSignals } from '@/lib/forex-server'

export async function GET(request: Request) {
  const pair = new URL(request.url).searchParams.get('pair')
  const headers = { 'Cache-Control': 'no-store' }
  if (!isPair(pair)) return Response.json({ error: 'Choose a supported currency pair.' }, { status: 400, headers })
  try {
    const payload = await getPayload({ config })
    return Response.json({ decisions: await readSharedSignals(payload, pair) }, { headers })
  } catch {
    return Response.json({ error: 'The decision feed is unavailable. Try again shortly.' }, { status: 503, headers })
  }
}
