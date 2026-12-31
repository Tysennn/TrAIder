import { redirect } from 'next/navigation'
import type { NextRequest } from 'next/server'

// Clear the session and redirect back to the site index.
export function GET(request: NextRequest) {
  const host = request.headers.get('host')
  const viewerOrigin = host ? `${request.nextUrl.protocol}//${host}` : 'http://localhost:3000'
  const origin = process.env.NEXT_PUBLIC_SITE_URL || viewerOrigin
  const logoutRedirect = new URL('/', origin).toString()

  redirect(`/api/admins/logout?redirect=${encodeURIComponent(logoutRedirect)}`)
}
