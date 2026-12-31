'use server'

import { redirect } from 'next/navigation'
import { cookies } from 'next/headers'
import { appCookieOptions, supabaseAuth } from '@/lib/supabase-auth'

type Result = { next?: 'dashboard' | 'profile' | 'password' | 'pin'; error?: string; offerPin?: boolean }
const field = (data: FormData, key: string) => {
  const value = data.get(key)
  return typeof value === 'string' ? value : ''
}
const emailFrom = (data: FormData) => field(data, 'email').trim().toLowerCase()
const validEmail = (email: string) => email.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)

export async function login(data: FormData): Promise<Result> {
  const email = emailFrom(data)
  const password = field(data, 'password')
  if (!validEmail(email) || !password || password.length > 128) return { error: 'Enter your email and password.' }
  const client = await supabaseAuth(true)
  const { data: auth, error } = await client.auth.signInWithPassword({ email, password })
  if (error) {
    const invalid = error.code === 'invalid_credentials' || error.code === 'email_not_confirmed'
    return invalid
      ? { error: 'We couldn’t sign you in with those details. Continue with an email PIN to sign in or create an account.', offerPin: true }
      : { error: error.status === 429 ? 'Too many attempts. Wait and try again.' : 'Sign-in is unavailable right now. Try again shortly.' }
  }
  return { next: auth.user?.user_metadata.pipline_onboarding === true ? 'profile' : 'dashboard' }
}

export async function sendPin(data: FormData): Promise<Result> {
  const email = emailFrom(data)
  if (!validEmail(email)) return { error: 'Enter a valid email address.' }
  const client = await supabaseAuth(true)
  const recovery = field(data, 'intent') === 'recovery'
  const { error } = recovery
    ? await client.auth.resetPasswordForEmail(email)
    : await client.auth.signInWithOtp({ email, options: { shouldCreateUser: true, data: { pipline_onboarding: true } } })
  if (error) {
    switch (error.code) {
      case 'email_address_not_authorized':
        return { error: 'This address isn’t allowed by the project’s test email sender. Use a Supabase project team email, or ask the project owner to configure custom SMTP for public sign-ups.' }
      case 'over_email_send_rate_limit':
        return { error: 'The project has reached its email sending limit. If it uses Supabase’s built-in sender, wait for the hourly allowance to reset before requesting another PIN.' }
      case 'over_request_rate_limit':
        return { error: 'Too many requests. Wait a few minutes before trying again.' }
      case 'signup_disabled':
        return { error: 'New account creation is disabled for this project. Ask the project owner to enable sign-ups in Supabase Auth.' }
      case 'email_provider_disabled':
        return { error: 'Email sign-in is disabled for this project. Ask the project owner to enable the Email provider in Supabase Auth.' }
      case 'email_address_invalid':
      case 'validation_failed':
        return { error: 'Supabase rejected the email address. Check the spelling and try again.' }
      default:
        if (error.status === 429) return { error: 'Too many email requests. Wait before asking for another PIN.' }
        return { error: 'The email service could not send a PIN. If it keeps happening, ask the project owner to check the Supabase Auth logs and SMTP settings.' }
    }
  }
  return { next: 'pin' }
}

export async function confirmPin(data: FormData): Promise<Result> {
  const email = emailFrom(data)
  const token = field(data, 'pin').trim()
  if (!validEmail(email) || !/^\d{6,8}$/.test(token)) return { error: 'Enter the full PIN from your email.' }
  const recovery = field(data, 'intent') === 'recovery'
  const client = await supabaseAuth(true)
  const { data: auth, error } = await client.auth.verifyOtp({ email, token, type: recovery ? 'recovery' : 'email' })
  if (error || !auth.user) return { error: error?.status === 429 ? 'Too many attempts. Wait before trying again.' : 'This PIN is incorrect or expired. Try again or request a new one.' }
  return { next: auth.user.user_metadata.pipline_onboarding === true ? 'profile' : recovery ? 'password' : 'dashboard' }
}

export async function savePassword(data: FormData): Promise<Result> {
  const password = field(data, 'password')
  if (password.length < 10 || password.length > 72 || new TextEncoder().encode(password).length > 72) return { error: 'Choose a password between 10 and 72 bytes.' }
  if (password !== field(data, 'confirmation')) return { error: 'The passwords do not match.' }
  const client = await supabaseAuth(true)
  const { data: { user } } = await client.auth.getUser()
  if (!user) return { error: 'Your verification session expired. Request another PIN.' }
  const givenName = field(data, 'givenName').trim()
  const surname = field(data, 'surname').trim()
  const middleName = field(data, 'middleName').trim()
  const onboarding = user.user_metadata.pipline_onboarding === true
  if (onboarding && (!givenName || !surname || [givenName, surname, middleName].some((name) => name.length > 80))) {
    return { error: 'Enter a given name and surname, up to 80 characters each.' }
  }
  const { error } = await client.auth.updateUser({ password, ...(onboarding ? {
    data: { givenName, surname, middleName, pipline_onboarding: false },
  } : {}) })
  if (error) return { error: error.code === 'same_password' ? 'Choose a password different from your current one.' : 'The password could not be saved. Try a different password or verify your email again.' }
  return { next: 'dashboard' }
}

export async function signOut() {
  const client = await supabaseAuth(true)
  const { error } = await client.auth.signOut({ scope: 'local' })
  if (error) {
    // Clear the browser session even if the provider is temporarily unreachable.
    const jar = await cookies()
    const base = appCookieOptions.name
    for (const { name } of jar.getAll()) if (name === base || name.startsWith(`${base}.`) || name.startsWith(`${base}-`)) jar.delete(name)
  }
  redirect('/')
}
