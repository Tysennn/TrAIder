import { supabaseAuth } from '@/lib/supabase-auth'
import AuthScreen from './auth-screen'
import Dashboard from './dashboard'
import PreviewEntry from './preview-entry'

export default async function Page() {
  const auth = await supabaseAuth()
  const { data: { user } } = await auth.auth.getUser()
  if (!user) {
    return process.env.NODE_ENV === 'development' && process.env.FIGMA_PUBLIC_URL
      ? <PreviewEntry />
      : <AuthScreen />
  }
  if (user.user_metadata.pipline_onboarding === true) {
    return <AuthScreen initialEmail={user.email} needsProfile />
  }
  const displayName = ['givenName', 'middleName', 'surname']
    .map((key) => user.user_metadata[key])
    .filter((value): value is string => typeof value === 'string' && Boolean(value.trim()))
    .map((name) => name.trim().slice(0, 80))
    .join(' ')
  return <Dashboard displayName={displayName} />
}
