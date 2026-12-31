import { createServerClient } from '@supabase/ssr'
import { NextResponse, type NextRequest } from 'next/server'
import { publicAnonKey } from '../utils/supabase/info'
import { appCookieOptions, supabaseUrl } from '@/lib/supabase-auth'

export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request })
  const cookie = appCookieOptions.name
  if (request.method === 'GET' && request.cookies.getAll().some(({ name }) => name === cookie || name.startsWith(`${cookie}.`))) {
    const supabase = createServerClient(supabaseUrl, publicAnonKey, {
      cookieOptions: appCookieOptions,
      cookies: {
        getAll: () => request.cookies.getAll(),
        setAll: (entries, headers) => {
          for (const { name, value } of entries) request.cookies.set(name, value)
          response = NextResponse.next({ request })
          for (const { name, value, options } of entries) response.cookies.set(name, value, options)
          for (const [name, value] of Object.entries(headers)) response.headers.set(name, value)
        },
      },
    })
    await supabase.auth.getUser()
  }
  response.headers.set('Cache-Control', 'private, no-store')
  return response
}

export const config = { matcher: '/' }
