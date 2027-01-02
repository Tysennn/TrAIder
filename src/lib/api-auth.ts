import config from '@payload-config'
import { getPayload, type Payload } from 'payload'
import { supabaseAuth } from '@/lib/supabase-auth'

const headers = { 'Cache-Control': 'no-store' }

export async function requireAdmin(request: Request): Promise<{ payload: Payload } | Response> {
  const payload = await getPayload({ config })
  const { user } = await payload.auth({ headers: request.headers })
  if (!user) {
    return Response.json({ error: 'Admin login required.' }, { status: 401, headers })
  }
  if (user.collection !== 'admins') {
    return Response.json({ error: 'Admin access required.' }, { status: 403, headers })
  }
  return { payload }
}

export async function requireLogin(request: Request): Promise<{ payload: Payload; userId: string } | Response> {
  const payload = await getPayload({ config })
  const { user: payloadUser } = await payload.auth({ headers: request.headers })
  if (payloadUser) {
    return { payload, userId: `payload:${String(payloadUser.id)}` }
  }
  try {
    const auth = await supabaseAuth()
    const { data: { user } } = await auth.auth.getUser()
    if (user) {
      return { payload, userId: `supabase:${user.id}` }
    }
  } catch {
    // Fall through to 401.
  }
  return Response.json({ error: 'Login required.' }, { status: 401, headers })
}
