import { createServerClient } from '@supabase/ssr'
import { cookies } from 'next/headers'
import { projectId, publicAnonKey } from '../../utils/supabase/info'

export const supabaseUrl = `https://${projectId}.supabase.co`
export const appCookieOptions = { name: 'traider-session', httpOnly: true, sameSite: 'lax' as const, path: '/', secure: process.env.NODE_ENV === 'production' }

export async function supabaseAuth(writable = false) {
  const jar = await cookies()
  return createServerClient(supabaseUrl, publicAnonKey, {
    cookieOptions: appCookieOptions,
    cookies: {
      getAll: () => jar.getAll(),
      setAll: (entries) => {
        if (writable) for (const { name, value, options } of entries) jar.set(name, value, options)
      },
    },
  })
}
